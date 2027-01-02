"""Automated repair endpoints. Development evidence, separate from benchmarks."""
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from discovery.minimize import Unsupported
from repairlab import engine, engine_store as store
from .minimizer_routes import require_execution
from .routes import DB, Key

router = APIRouter(prefix="/api/v1/repairs", tags=["Automated Repair"])
Strategy = Literal[tuple(engine.STRATEGIES)]


class Ref(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    type: Literal["minimization", "discovery", "audit"]
    id: str | None = Field(default=None, max_length=80)
    run: str | None = Field(default=None, max_length=80)
    case: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def complete(self):
        wanted = {"id"} if self.type == "minimization" else {"run", "case"}
        if {k for k in ("id", "run", "case") if getattr(self, k)} != wanted:
            raise ValueError("A minimization needs id; other sources need run and case")
        return self


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: Ref
    strategies: list[Strategy] | None = Field(default=None, min_length=1, max_length=len(engine.STRATEGIES),
                                              description="Omit to evaluate the recommended strategies")
    repeats: int = Field(default=store.LIMITS["default_repeats"], ge=1, le=store.LIMITS["repeats"])
    guard_repeats: int = Field(default=store.LIMITS["default_guard_repeats"], ge=1, le=store.LIMITS["guard_repeats"])
    max_requests: int = Field(default=store.LIMITS["default_requests"], ge=1, le=store.LIMITS["max_requests"])
    timeout_s: int | None = Field(default=None, ge=1, le=300)


class Decision(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["apply", "revert"]
    strategy: Strategy | None = None


def load(db, ref):
    try:
        return store.load_source(db, ref.model_dump(exclude_none=True), testing=db.testing)
    except (LookupError, ValueError) as exc:
        if isinstance(exc, Unsupported):
            raise HTTPException(409, str(exc)) from None
        raise HTTPException(404, str(exc)) from None


def visible(db, uid):
    try:
        row = store.get(db, uid)
    except LookupError:
        row = None
    if row is None or row["origin"] == "mock" and not db.testing:
        raise HTTPException(404, "Repair not found")
    return row


@router.post("/preview")
def preview(body: Plan, db: DB) -> dict:
    """Recommendations, exact prompt changes and request cost. Sends no model request."""
    return store.preview(load(db, body.source), body.model_dump(exclude={"source"}))


@router.post("/runs", status_code=202)
def start(body: Plan, request: Request, db: DB, key: Key = None) -> dict:
    """Queue a bounded evaluation of several strategies against matched baselines."""
    engine_ = request.app.state.engine
    source = load(db, body.source)
    require_execution(engine_, db, source["origin"], source["model"], source["digest"])
    config = dict(body.model_dump(exclude={"source", "timeout_s"}), timeout_s=body.timeout_s or engine_.timeout)
    try:
        uid = store.create(db, source, config, key=key or uuid4().hex)
    except Unsupported as exc:
        raise HTTPException(422, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return store.describe(db, store.get(db, uid))


@router.get("/runs")
def runs(db: DB) -> list[dict]:
    """Newest repair evaluations first."""
    return store.listing(db, testing=db.testing)


@router.get("/runs/{run_id}")
def detail(run_id: str, db: DB) -> dict:
    """Comparison, regressions, responses, verdicts and uncertainty."""
    visible(db, run_id)
    return store.detail(db, run_id)


@router.post("/runs/{run_id}/decision")
def decision(run_id: str, body: Decision, db: DB) -> dict:
    """Record the configuration in use, or revert to the original. History is kept."""
    visible(db, run_id)
    try:
        store.decide(db, run_id, body.action, body.strategy)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    current, history = store.applied(db, run_id)
    return dict(applied=current, history=history)


@router.post("/runs/{run_id}/{action}", status_code=202)
def control(run_id: str, action: Literal["pause", "resume", "cancel"], request: Request, db: DB) -> dict:
    """Apply a transition at the next request boundary."""
    row = visible(db, run_id)
    if action == "resume":
        require_execution(request.app.state.engine, db, row["origin"], row["model"], row["digest"])
    try:
        store.control(db, run_id, action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return store.describe(db, store.get(db, run_id))


@router.get("/runs/{run_id}/config", response_class=Response)
def export(run_id: str, db: DB):
    """Download the configuration in use with its evidence and a SHA-256 checksum."""
    visible(db, run_id)
    try:
        body = store.export(db, run_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return Response(body, media_type="application/json; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{run_id}-repair-configuration.json"'})
