from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Category = Literal["billing", "account", "technical", "feature_request", "general"]


class TicketInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=10000)


class TriageResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    category: Category
    priority: Literal["low", "medium", "high"]
    summary: str = Field(min_length=10, max_length=400)
    suggested_steps: list[str] = Field(min_length=1, max_length=5)

    # Each item is validated separately so empty model-generated steps fail validation.
    @field_validator("suggested_steps")
    @classmethod
    def nonempty_steps(cls, steps):
        if any(not step.strip() or len(step) > 300 for step in steps):
            raise ValueError("Steps must contain 1–300 characters")
        return steps
