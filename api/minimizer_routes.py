"""Failure Minimizer endpoints. Exploratory evidence, separate from audits and benchmarks."""
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from discovery import minimize_store as store
from discovery.minimize import Unsupported
from repairlab.mitigations import STRATEGY_ORDER
from storage.database import digest
from .discovery_routes import require_model, require_worker
from .routes import DB, Key

router = APIRouter(prefix="/api/v1/minimizer", tags=["Failure Minimizer"])


class SourceRef(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    discovery_run: str | None = Field(default=None, max_length=80)
    node_id: str | None = Field(default=None, max_length=300)
    audit_run: str | None = Field(default=None, max_length=80)
    case_id: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def one_source(self):
        found = (bool(self.discovery_run and self.node_id), bool(self.audit_run and self.case_id))
        if sum(found) != 1:
            raise ValueError("Give either a discovery test case or an audit case")
        return self


class Start(SourceRef):
    repeats: int = Field(default=store.LIMITS["default_repeats"], ge=1, le=store.LIMITS["repeats"],
                         description="Trials per candidate input")
    required: int = Field(default=store.LIMITS["default_repeats"], ge=1, le=store.LIMITS["repeats"],
                          description="Trials that must reproduce the same failure")
    verify_repeats: int = Field(default=store.LIMITS["default_verify"], ge=1, le=store.LIMITS["verify_repeats"])
    max_requests: int = Field(default=store.LIMITS["default_requests"], ge=2, le=store.LIMITS["max_requests"])
    timeout_s: int | None = Field(default=None, ge=1, le=300)


class Retest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    strategy: Literal[STRATEGY_ORDER]
    repeats: int = Field(default=3, ge=1, le=store.LIMITS["retest_repeats"])


def load_source(db, ref):
    try:
        if ref.discovery_run:
            row = db.execute("SELECT origin FROM discovery_runs WHERE id=?", (ref.discovery_run,)).fetchone()
            if not row or row["origin"] == "mock" and not db.testing:
                raise LookupError("Discovery run not found")
            return store.discovery_source(db, ref.discovery_run, ref.node_id)
        return store.audit_source(db, ref.audit_run, ref.case_id, testing=db.testing)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except Unsupported as exc:
        raise HTTPException(409, str(exc)) from None


def visible(db, uid):
    try:
        row = store.get(db, uid)
    except LookupError:
        row = None
    if row is None or row["origin"] == "mock" and not db.testing:
        raise HTTPException(404, "Minimization not found")
    return row


def require_execution(engine, db, origin, model, sha):
    require_worker(engine)
    if (origin == "local") == engine.testing:
        raise HTTPException(409, "Real execution disabled in test mode" if engine.testing
                            else "Simulation is restricted to isolated tests")
    if origin == "local":
        require_model(engine, db, digest([model, sha]))


@router.post("/preview")
def preview(body: SourceRef, db: DB) -> dict:
    """Describe the failing input and removable pieces. Sends no model request."""
    return dict(store.describe_source(load_source(db, body)), limits=store.LIMITS)


@router.post("/runs", status_code=202)
def start(body: Start, request: Request, db: DB, key: Key = None) -> dict:
    """Queue a bounded minimization. Send Idempotency-Key for safe client retries."""
    engine = request.app.state.engine
    source = load_source(db, body)
    require_execution(engine, db, source["origin"], source["model"], source["digest"])
    config = dict(timeout_s=body.timeout_s or engine.timeout,
                  **{k: getattr(body, k) for k in ("repeats", "required", "verify_repeats", "max_requests")})
    try:
        uid = store.create(db, source, config, key=key or uuid4().hex)
    except Unsupported as exc:
        raise HTTPException(422, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return store.describe(db, store.get(db, uid))


@router.get("/runs")
def runs(db: DB) -> list[dict]:
    """Newest minimizations first."""
    return store.listing(db, testing=db.testing)


@router.get("/runs/{run_id}")
def detail(run_id: str, db: DB) -> dict:
    """Prompts, reduction history, success rate, inference count and uncertainty."""
    if visible(db, run_id)["kind"] != "minimize":
        raise HTTPException(404, "Minimization not found")
    return store.detail(db, run_id)


@router.post("/runs/{run_id}/retest", status_code=202)
def retest(run_id: str, body: Retest, request: Request, db: DB, key: Key = None) -> dict:
    """Queue matched baseline and mitigated trials of the minimized input."""
    row, engine = visible(db, run_id), request.app.state.engine
    if row["kind"] != "minimize" or row["state"] != "COMPLETED":
        raise HTTPException(409, "Retest a completed minimization")
    require_execution(engine, db, row["origin"], row["model"], row["digest"])
    try:
        uid = store.create_retest(db, run_id, body.strategy, body.repeats, engine.timeout, key=key or uuid4().hex)
    except Unsupported as exc:
        raise HTTPException(422, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return store.describe(db, store.get(db, uid))


@router.post("/runs/{run_id}/{action}", status_code=202)
def control(run_id: str, action: Literal["pause", "resume", "cancel"], request: Request, db: DB) -> dict:
    """Apply a transition at the next request boundary. Retests accept the same actions."""
    row = visible(db, run_id)
    if action == "resume":
        require_execution(request.app.state.engine, db, row["origin"], row["model"], row["digest"])
    try:
        store.control(db, run_id, action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return store.describe(db, store.get(db, run_id))


@router.get("/runs/{run_id}/package", response_class=Response)
def package(run_id: str, db: DB):
    """Download the reproducible failure package as a ZIP."""
    visible(db, run_id)
    try:
        body = store.package(db, run_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return Response(body, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{run_id}-failure-package.zip"'})
