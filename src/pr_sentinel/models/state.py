from typing import Literal, Optional
from pydantic import BaseModel, Field


class PostedComment(BaseModel):
    comment_id: Optional[int] = None  # GitHub review comment ID
    fingerprint: str
    path: str
    line: int
    category: str
    severity: Literal["blocker", "warning", "info"] = "warning"
    status: Literal["open", "resolved", "warned"] = "open"




class PRState(BaseModel):
    pr_id: int
    last_result: Literal["CLEAN", "FINDINGS", "SILENT"] = "SILENT"
    posted: list[PostedComment] = Field(default_factory=list)
