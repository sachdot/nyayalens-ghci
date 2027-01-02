import asyncio
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from storage.database import DEFAULT
from .discovery_routes import router as discovery_router
from .minimizer_routes import router as minimizer_router
from .repair_routes import router as repair_router
from .routes import router
from .schemas import Error
from .service import Engine, LOG


def problem(request,status,message,fields=None):
    return JSONResponse(status_code=status,content=Error(
        code={404:"not_found",409:"conflict",422:"invalid_request",503:"unavailable",
              500:"internal_error"}.get(status,"request_error"),
        request_id=request.state.rid,message=message,details=fields or [],retryable=status in (500,503)
    ).model_dump())


def create_app(path=None,*,testing=False,worker=True,timeout=180,mock=None,discovery=None,localhost=False):
    if testing and path is None:
        raise ValueError("Provide an isolated test database")
    if not 1<=timeout<=300:
        raise ValueError("Timeout must be between 1 and 300 seconds")
    engine = Engine(Path(path or DEFAULT),testing,worker,timeout,mock,discovery)

    @asynccontextmanager
    async def lifespan(app):
        await asyncio.to_thread(engine.start)
        try:
            yield
        finally:
            await asyncio.to_thread(engine.close)

    app = FastAPI(title="NyayaLens",version="1.0.0",lifespan=lifespan,
                  description="GenAI Fairness, Reliability and Multilingual Safety Evaluation Platform")
    app.state.engine = engine
    origins = ["http://127.0.0.1:5173", "http://127.0.0.1:3000"]
    if localhost:
        origins.extend(["http://localhost:5173", "http://localhost:3000"])
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST"],
                       allow_headers=["Content-Type","Idempotency-Key"],expose_headers=["X-Request-ID","Content-Disposition"])

    @app.middleware("http")
    async def boundary(request,call_next):
        request.state.rid = uuid4().hex
        allowed = {"localhost","127.0.0.1"} | ({"testserver"} if testing else set())
        host = request.headers.get("host","").lower()
        origin = request.headers.get("origin")
        try:
            if host.split(":")[0] not in allowed:
                response = problem(request,400,"Unapproved host")
            elif origin and origin not in origins and origin!="http://"+host:
                response = problem(request,403,"Unapproved origin")
            else:
                response = await call_next(request)
        except Exception as exc:
            LOG.error(json.dumps(dict(kind=type(exc).__name__,request_id=request.state.rid)))
            response = problem(request,500,"Unexpected backend error")
        response.headers["X-Request-ID"] = request.state.rid
        response.headers["Cache-Control"] = "no-store"
        LOG.info(json.dumps(dict(request_id=request.state.rid,method=request.method,status=response.status_code)))
        return response

    @app.exception_handler(HTTPException)
    async def http(request,exc):
        return problem(request,exc.status_code,exc.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):
        return problem(request,422,"Invalid request",[str(e["loc"][:2]) for e in exc.errors()])

    @app.exception_handler(sqlite3.Error)
    async def database(request,exc):
        return problem(request,503,"Database unavailable")

    @app.exception_handler(ValueError)
    async def conflict(request,exc):
        return problem(request,409,"Incompatible state or configuration")

    for routes in (router,discovery_router,minimizer_router,repair_router):
        app.include_router(routes,responses={s:{"model":Error,"description":label} for s,label in
            [(404,"Unknown resource"),(409,"State conflict"),(422,"Invalid input"),
             (503,"Required service unavailable"),(500,"Unexpected error")]})
    return app


app = create_app(os.getenv("NYAYA_DB"),worker=os.getenv("NYAYA_WORKER","1")=="1",
                 localhost=os.getenv("NYAYA_LOCALHOST","0")=="1",timeout=int(os.getenv("NYAYA_TIMEOUT","180")))
