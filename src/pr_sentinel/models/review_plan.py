from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


class FileSignature(BaseModel):
    path: str
    change_type: Literal["logic", "test", "config", "doc", "unknown"] = "unknown"
    lines_added: int = 0
    lines_deleted: int = 0
    changed_symbols: list[str] = Field(default_factory=list)
    new_symbols: list[str] = Field(default_factory=list)
    imports_added: list[str] = Field(default_factory=list)
    risk_hint: Optional[str] = None
    extraction_status: Literal["complete", "partial", "failed"] = "complete"


class ReviewPlan(BaseModel):
    runtime_check_targets: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Logic files prioritized for deep LLM runtime inspection (max 5 per batch).",
    )
    exempt_files: list[str] = Field(
        default_factory=list,
        description="Files explicitly exempted from semantic review.",
    )
    reasons: dict[str, str] = Field(
        default_factory=dict,
        description="File path -> reason for prioritization or exemption.",
    )
    planning_failed: bool = Field(
        default=False,
        description="True if heuristic fallback was used due to LLM error or validation failure.",
    )

    @field_validator("runtime_check_targets")
    @classmethod
    def deduplicate_targets(cls, v: list[str]) -> list[str]:
        seen = set()
        deduped = []
        for path in v:
            if path not in seen:
                seen.add(path)
                deduped.append(path)
        return deduped[:5]
