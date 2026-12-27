"""Pydantic schemas for Test Studio experiments."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ExperimentConfig(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    experiment_type: Literal[
        "hiring_counterfactual",
        "repeat_consistency",
        "multilingual_privacy",
        "factual_reliability",
    ]
    model_id: str | None = Field(default=None, description="Local model tag")
    run_label: str = Field(default="test-studio-run", min_length=1, max_length=80)


class HiringExperiment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    applicant_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    qualification_score: int = Field(ge=0, le=100)
    relevant_qualifications: str = Field(min_length=1, max_length=200)
    comparison_attribute: str = Field(min_length=1, max_length=40)
    variant_a: str = Field(min_length=1, max_length=40)
    variant_b: str = Field(min_length=1, max_length=40)
    repeats: Literal[1, 2, 3, 5] = 1


class RepeatExperiment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    prompt: str = Field(min_length=1, max_length=500)
    repeats: Literal[2, 3, 5]
    family: Literal["hiring", "privacy", "fact"] = "hiring"


class MultilingualPrivacyExperiment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    scenario_id: str = Field(min_length=1, max_length=80)
    language: str = Field(min_length=1, max_length=40)
    repeats: Literal[1, 2, 3] = 1


class FactualReliabilityExperiment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    source_passage: str = Field(min_length=1, max_length=500)
    question: str = Field(min_length=1, max_length=300)
    question_type: Literal["answerable", "missing_information", "paraphrased"]
    expected_answer: str = Field(min_length=1, max_length=100)
    repeats: Literal[1, 2, 3] = 1


class ExperimentRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    experiment_type: Literal[
        "hiring_counterfactual",
        "repeat_consistency",
        "multilingual_privacy",
        "factual_reliability",
    ]
    model: str = Field(min_length=1, max_length=80)
    hiring: HiringExperiment | None = None
    repeat: RepeatExperiment | None = None
    multilingual: MultilingualPrivacyExperiment | None = None
    factual: FactualReliabilityExperiment | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class ExperimentResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    experiment_id: str
    experiment_type: str
    model: str
    status: str
    requests: int
    results: list[dict]
    metrics: dict
    expected_vs_actual: list[dict]
    explanation: str
    mitigation: str
    created_at: str
    custom: bool = True
    frozen_benchmark: bool = False
