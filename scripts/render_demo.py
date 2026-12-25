"""Serve only the built, read-only Render demo, never the local evaluation API."""
import os
from pathlib import Path

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


class DemoFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            requested = Path(path)
            if (
                exc.status_code != 404
                or requested.suffix
                or requested.parts[:1] in (("assets",), ("api",))
            ):
                raise
            response = FileResponse(DIST / "index.html")
        response.headers["Content-Security-Policy"] = "connect-src 'self'; object-src 'none'; base-uri 'self'"
        return response


app = Starlette(routes=[Mount("/", app=DemoFiles(directory=DIST, html=True))])

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
