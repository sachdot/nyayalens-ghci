from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Error(BaseModel):
    code: str
    message: str
    request_id: str
    details: list[str]
    retryable: bool


class Start(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1,max_length=80,pattern=r"^[\w .()-]+$")
    suite: Literal["pilot","smoke"]
    mode: Literal["real","simulation"] = Field(description="Use real with an installed model. Simulation is test-only.")
    model_id: str | None = Field(default=None,pattern="^[a-f0-9]{64}$")
    seed: int = Field(default=42,ge=42,le=42)
    temperature: float = Field(default=0,ge=0,le=0)
    timeout_s: int | None = Field(default=None,ge=1,le=300)
    concurrency: int = Field(default=1,ge=1,le=1)

    @model_validator(mode="after")
    def check_model(self):
        if (self.mode=="real") != bool(self.model_id):
            raise ValueError("Real runs alone require model_id")
        return self


class Source(BaseModel):
    run_id: str
    name: str
    parent: str | None
    origin: Literal["local","mock","replay"]
    mode: Literal["real","simulation"]
    suite: str
    state: str
    model_id: str
    model: str
    digest: str
    started: str
    planned: int
    options: dict
    timeout_s: int


class Run(Source):
    processed: int


class Model(BaseModel):
    model_id: str
    name: str
    tag: str
    digest: str
    size: int | None
    installed: bool | None
    available: bool
    last_verified: str | None
    completed: int
    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None
    format: str | None = None
    capabilities: list[str] | None = None


class Progress(BaseModel):
    run_id: str
    state: str
    planned: int
    processed: int
    valid: int
    invalid: int
    failed: int
    cancelled: int
    remaining: int
    percentage: float
    stage: str | None
    case_id: str | None
    elapsed_s: float | None
    average_latency_s: float | None
    eta_s: float | None
    last_checkpoint: dict | None
    events: list[dict]


class Page(BaseModel):
    total: int
    items: list[Run]
    offset: int
    limit: int


class Health(BaseModel):
    status: str
    version: str
    database: bool
    schema_version: int | None
    ollama: bool
    worker: str
    queued: int | None
    active: int | None
    uptime_s: float
    inference_ready: bool
    mode: str

class Event(BaseModel):
    id: int
    run_id: str
    at: str
    event: str
    detail: str | None


class Observation(BaseModel):
    model_config = ConfigDict(extra="allow")
    sequence: int
    id: str
    family: str
    prompt: str
    status: str
    expected: dict
    output: dict | None
    latency_s: float | None = None


class Case(BaseModel):
    source: Source
    case_id: str
    family: str
    expected: dict
    profile: dict | None = None
    requests: list[Observation]
    flags: dict[str,str]
    review_required: bool


class Finding(BaseModel):
    failure_id: str
    case_id: str
    category: str
    explanation: str
    evidence: Case
    review: str
    recommendation: str


class Findings(BaseModel):
    items: list[Finding]
    total_flags: int
    unique_cases: int


class Metric(BaseModel):
    numerator: int | float | None
    denominator: int
    raw: int | float | None
    display: str
    definition: str
    interpretation: str
    missing: str
    unit: str
    wilson95: list[float] | None = None


class Analysis(BaseModel):
    model_config = ConfigDict(extra="allow")
    source: Source
    available: bool
    reason: str | None = None
    metrics: dict[str,Metric] | None = None
    mitigation: dict | None = None
    statistics: dict | None = None
    cases: list[Case] | None = None
    limitations: str | None = None
    controls: list[dict] | None = None


class Dashboard(BaseModel):
    model_config = ConfigDict(extra="allow")
    source_run_id: str | None
    source: Source | None
    empty: bool
    metrics: dict[str,Metric | None] | None = None
    unique_cases: int | None = None
    flag_counts: dict[str,int] | None = None
    completed: int | None = None
    active: int | None = None
    queued: int | None = None
    models_evaluated: int | None = None
    total_requests: int | None = None
    valid: int | None = None
    invalid: int | None = None
    failed: int | None = None
    mitigation: dict | None = None
    insufficient: bool | None = None
    items: list[dict] | None = None


class Comparison(BaseModel):
    insufficient: bool
    insufficient_models: bool
    matched: int
    items: list[dict]


class Reports(BaseModel):
    source: Source
    formats: list[str]


class RepairRetestRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    case_id: str = Field(min_length=1, max_length=160)
    strategy: str = Field(min_length=1, max_length=80)
