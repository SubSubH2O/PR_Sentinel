from typing import Literal
from pydantic import BaseModel, Field

class PRFile(BaseModel):
    path: str
    status: Literal["added", "modified", "deleted", "renamed"]
    blob_sha: str
    diff: str = ""
    language: str = "unknown"


class SkippedFile(BaseModel):
    path: str
    reason: str

class NonLogicFile(BaseModel):
    path: str
    by: Literal["rule", "ast", "llm"]

class LogicFile(BaseModel):
    path: str
    by: Literal["rule", "ast", "llm"]
    language: str = "unknown"
    supports: list[str] = Field(default_factory=list)
    reason: str = ""

class PRMeta(BaseModel):
    pr_id: int
    base: str
    head: str
    head_sha: str
    author: str

class SecretCandidate(BaseModel):
    id: str    
    path: str
    line: int
    type: str
    masked: str

class SecretVerdict(BaseModel):
    id: str
    is_real: bool

class BlackBoard(BaseModel):
    meta: PRMeta
    files: list[PRFile] = Field(default_factory=list)
    skipped: list[SkippedFile] = Field(default_factory=list)
    non_logic_files: list[NonLogicFile] = Field(default_factory=list)
    logic_files: list[LogicFile] = Field(default_factory=list)
    secret_candidates: list[SecretCandidate] = Field(default_factory=list)
    secret_verdicts: list[SecretVerdict] = Field(default_factory=list)