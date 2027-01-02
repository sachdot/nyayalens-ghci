"""Failure Discovery endpoints. Exploratory evidence, separate from audits and benchmarks."""
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from discovery import DISCLAIMER, store, views
from discovery.transforms import CASE_BY_ID, CATEGORIES, TRANSFORM_BY_ID, NotApplicable, RELATIONS, build, catalogue
from storage.database import digest
from .routes import DB, Key

router = APIRouter(prefix="/api/v1/discovery", tags=["Failure Discovery"])
LIMITS = dict(max_requests=200, default_requests=40, control_repeats=4, confirm_repeats=4, max_depth=3,
              max_children=6, reproduction_repeats=10)
CaseId = Literal[tuple(CASE_BY_ID)]
Category = Literal[tuple(CATEGORIES)]


class DiscoveryStart(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80, pattern=r"^[\w .()-]+$")
    mode: Literal["real", "simulation"] = Field(default="real", description="Simulation is test-only.")
    model_id: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    cases: list[CaseId] = Field(min_length=1, max_length=len(CASE_BY_ID))
    categories: list[Category] = Field(default=list(CATEGORIES), min_length=1, max_length=len(CATEGORIES))
    max_requests: int = Field(default=LIMITS["default_requests"], ge=3, le=LIMITS["max_requests"],
                              description="Hard limit on recorded model requests, including exact repeats")
    control_repeats: int = Field(default=1, ge=1, le=LIMITS["control_repeats"])
    confirm_repeats: int = Field(default=1, ge=0, le=LIMITS["confirm_repeats"])
    max_depth: int = Field(default=2, ge=1, le=LIMITS["max_depth"])
    max_children: int = Field(default=3, ge=1, le=LIMITS["max_children"])
    seed: int = Field(default=42, ge=0, le=2**31 - 1, description="Orders equally ranked candidates")
    timeout_s: int | None = Field(default=None, ge=1, le=300)


class Reproduce(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    repeats: int = Field(default=3, ge=1, le=LIMITS["reproduction_repeats"])


def visible(db, uid):
    """Hide simulated runs outside isolated tests."""
    try:
        row = store.get(db, uid)
    except LookupError:
        row = None
    if row is None or row["origin"] == "mock" and not db.testing:
        raise HTTPException(404, "Discovery run not found")
    return row


def require_worker(engine):
    if engine.status != "running":
        raise HTTPException(503, "Worker unavailable. Start the API with NYAYA_WORKER=1.")


def require_model(engine, db, model_id):
    online, models = engine.models(db)
    model = next((m for m in models if m["model_id"] == model_id and m["available"]), None)
    if not online or not model:
        raise HTTPException(503, "Selected local model unavailable. Models are never downloaded automatically.")
    return model


@router.get("/catalogue")
def read_catalogue() -> dict:
    """List synthetic cases, transformations, expected relations and limits."""
    return dict(catalogue(), limits=LIMITS, disclaimer=DISCLAIMER)


@router.get("/preview")
def preview(case_id: CaseId, transform: Annotated[list[str], Query(min_length=1, max_length=3)]) -> dict:
    """Render a transformation without sending any model request."""
    if not set(transform) <= set(TRANSFORM_BY_ID):
        raise HTTPException(422, "Unknown transformation")
    try:
        changed = build(case_id, transform)
    except NotApplicable as exc:
        raise HTTPException(422, str(exc)) from None
    return dict(case_id=case_id, transforms=transform, original=build(case_id), transformed=changed,
                relation_rule=RELATIONS[changed["relation"]])


@router.post("/runs", status_code=202)
def start(body: DiscoveryStart, request: Request, db: DB, key: Key = None) -> dict:
    """Queue a bounded exploration. Send Idempotency-Key for safe client retries."""
    engine = request.app.state.engine
    if body.mode == "simulation" and not engine.testing:
        raise HTTPException(422, "Simulation is restricted to isolated tests")
    if body.mode == "real" and engine.testing:
        raise HTTPException(409, "Real execution disabled in test mode")
    cases, categories = list(dict.fromkeys(body.cases)), [c for c in CATEGORIES if c in body.categories]
    controls = len(cases) * (1 + body.control_repeats)
    if body.max_requests <= controls:
        raise HTTPException(422, f"The request limit must exceed the {controls} requests needed for "
                                 "originals and their exact-repeat controls")
    require_worker(engine)
    if body.mode == "real":
        model = require_model(engine, db, body.model_id)
        name, sha, origin = model["name"], model["digest"], "local"
    else:
        name, sha, origin = "reference-simulation", digest("reference-v1"), "mock"
    config = dict(cases=cases, categories=categories, timeout_s=body.timeout_s or engine.timeout,
                  **{k: getattr(body, k) for k in ("max_requests", "control_repeats", "confirm_repeats",
                                                   "max_depth", "max_children", "seed")})
    try:
        uid = store.create(db, key=key or uuid4().hex, name=body.name, model=name, sha=sha, origin=origin, config=config)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return views.describe(db, store.get(db, uid))


@router.get("/runs")
def runs(db: DB) -> list[dict]:
    """Newest discovery and reproduction runs first."""
    return views.listing(db, testing=db.testing)


@router.get("/runs/{run_id}")
def detail(run_id: str, db: DB) -> dict:
    """Progress, exploration tree, heatmap and every recorded observation."""
    visible(db, run_id)
    return views.detail(db, run_id)


@router.post("/runs/{run_id}/nodes/{node_id}/reproduce", status_code=202)
def reproduce(run_id: str, node_id: str, body: Reproduce, request: Request, db: DB, key: Key = None) -> dict:
    """Queue exact repeats of one test case beside its original, as a linked run."""
    row, engine = visible(db, run_id), request.app.state.engine
    if row["kind"] != "exploration":
        raise HTTPException(409, "Reproduce from the original discovery run")
    require_worker(engine)
    if row["origin"] == "local":
        require_model(engine, db, digest([row["model"], row["digest"]]))
    try:
        uid = store.create_reproduction(db, row, node_id, key=key or uuid4().hex, repeats=body.repeats,
                                        timeout=engine.timeout)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return views.describe(db, store.get(db, uid))


@router.post("/runs/{run_id}/{action}", status_code=202)
def control(run_id: str, action: Literal["pause", "resume", "cancel"], request: Request, db: DB) -> dict:
    """Apply a transition at the next request boundary."""
    row, engine = visible(db, run_id), request.app.state.engine
    if action == "resume":
        require_worker(engine)
        if row["origin"] == "local":
            require_model(engine, db, digest([row["model"], row["digest"]]))
    try:
        store.control(db, run_id, action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return views.describe(db, store.get(db, run_id))


@router.get("/runs/{run_id}/export", response_class=Response)
def export(run_id: str, db: DB, format: Literal["json", "jsonl", "csv"] = "json"):
    """Download exploratory evidence. The JSON bundle carries a SHA-256 checksum."""
    visible(db, run_id)
    return Response(views.export(db, run_id, format), media_type=views.EXPORTS[format] + "; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{run_id}-exploratory.{format}"'})
