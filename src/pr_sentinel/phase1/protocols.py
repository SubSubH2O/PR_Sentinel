from dataclasses import dataclass
from typing import Any, Callable, Protocol
from pydantic import BaseModel

from src.pr_sentinel.phase1.tools.classifier import ClassifierResponse
from src.pr_sentinel.phase1.tools.judge import JudgeResponse
from src.pr_sentinel.phase1.tools.role_classify import RoleClassifyResponse
from src.pr_sentinel.phase1.tools.secret_verify import SecretVerifyResponse


class Dispatcher(Protocol):
    """Protocol for the AI Orchestrator decision-maker."""
    def __call__(self, summary: dict[str, Any]) -> dict[str, Any]: ...


class SecretVerifier(Protocol):
    """Protocol for semantic secret verification."""
    def __call__(self, prompt: str) -> SecretVerifyResponse: ...


class FileClassifier(Protocol):
    """Protocol for ambiguous file classification."""
    def __call__(self, prompt: str) -> ClassifierResponse: ...


class RoleClassifier(Protocol):
    """Protocol for async consumer vs supplier role classification."""
    def __call__(self, prompt: str) -> RoleClassifyResponse: ...


class DraftJudge(Protocol):
    """Protocol for binary keep/drop draft evaluation."""
    def __call__(self, prompt: str) -> JudgeResponse: ...


@dataclass(frozen=True)
class ToolDefinition:
    """Metadata specification for a tool registered in Phase 1."""
    name: str
    fn: Callable[..., dict[str, Any]]
    requires_llm: bool = False
    description: str = ""
