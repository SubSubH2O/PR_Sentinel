from typing import Literal, Optional
from pydantic import BaseModel, Field


class PostedComment(BaseModel):
    comment_id: Optional[int] = None  # GitHub review comment ID
    fingerprint: str
    path: str
    line: int
    category: str
    status: Literal["open", "resolved"] = "open"


class PRState(BaseModel):
    pr_id: int
    last_result: Literal["CLEAN", "FINDINGS", "SILENT"] = "SILENT"
    posted: list[PostedComment] = Field(default_factory=list)
