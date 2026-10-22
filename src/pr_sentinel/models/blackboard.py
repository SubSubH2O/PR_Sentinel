from typing import Literal
from pydantic import BaseModel, Field, field_validator

from src.pr_sentinel.models.review_plan import FileSignature

class PRFile(BaseModel):
    path: str
    status: Literal["added", "modified", "deleted", "removed", "renamed"]
    blob_sha: str
    diff: str = ""
    language: str = "unknown"

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, v: str) -> str:
        if v == "removed":
            return "deleted"
        return v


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

class CoveredFile(BaseModel):
    logic_file: str
    test_files: list[str] = Field(default_factory=list)
    mapped_by: Literal["import", "name", "agent"] = "import"
    verified_by_ast: bool = False

class MissingTest(BaseModel):
    path: str
    searched: list[str] = Field(default_factory=list)

class AstTestCheckResult(BaseModel):
    logic_file: str
    test_file: str
    symbol: str
    called: bool
    skipped: bool
    has_assertions: bool
    mocked: bool

class AsyncCheckResult(BaseModel):
    path: str
    checked: bool = True

class RuntimeCheckResult(BaseModel):
    path: str
    checked: bool = True

class CommentDraft(BaseModel):
    id: str
    fingerprint: str
    path: str
    line: int
    category: Literal["secret", "missing_test", "not_tested", "unhandled_async", "runtime_error"]
    severity: Literal["blocker", "warning", "info"]
    basis: Literal["search", "secret_verified", "ast", "llm", "static"]
    issue: str
    evidence: str
    suggestion: str = ""
    rule: str = ""
    verdict: Literal["skipped", "keep", "drop"] | None = None

class BlackBoard(BaseModel):
    meta: PRMeta
    files: list[PRFile] = Field(default_factory=list)
    skipped: list[SkippedFile] = Field(default_factory=list)
    non_logic_files: list[NonLogicFile] = Field(default_factory=list)
    logic_files: list[LogicFile] = Field(default_factory=list)
    secret_candidates: list[SecretCandidate] = Field(default_factory=list)
    secret_verdicts: list[SecretVerdict] = Field(default_factory=list)
    covered_files: list[CoveredFile] = Field(default_factory=list)
    missing_tests: list[MissingTest] = Field(default_factory=list)
    ast_test_checks: list[AstTestCheckResult] = Field(default_factory=list)
    async_checks: list[AsyncCheckResult] = Field(default_factory=list)
    runtime_checks: list[RuntimeCheckResult] = Field(default_factory=list)
    comment_drafts: list[CommentDraft] = Field(default_factory=list)
    signatures: list[FileSignature] = Field(default_factory=list)