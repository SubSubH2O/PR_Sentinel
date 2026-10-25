import os
from typing import Literal
from pydantic import BaseModel, Field


class DefenseRecord(BaseModel):
    """Encapsulates the Defender's response to an accusation."""
    rebuttal: str
    status: Literal["CONCEDED", "REFUTED"]
    actionable_fix: str | None = None
    external_files_inspected: list[str] = Field(default_factory=list)


class JudgeRecord(BaseModel):
    """Encapsulates the Arbiter Judge's decision on a disputed finding."""
    verdict: Literal["KEEP", "DROP"]
    reason: str
    actionable_fix: str | None = None


class FindingRecord(BaseModel):
    """Tracks the lifecycle of a single defect candidate across all layers."""
    id: str
    file: str
    line: int
    category: str
    source_layer: Literal["layer1_deterministic", "layer2_reviewer"] = "layer2_reviewer"
    accusation: str
    scope_snippet: str = ""
    defense: DefenseRecord | None = None
    judge: JudgeRecord | None = None
    actionable_fix: str | None = None
    final_status: Literal["NEEDS_DEFENSE", "CONFIRMED", "DROPPED"] = "NEEDS_DEFENSE"


class FileRecord(BaseModel):
    """Tracks inspection state and findings for a single file in the PR."""
    path: str
    status: Literal["added", "modified", "deleted"] = "modified"
    diff_hash: str = ""
    diff: str = ""
    full_content: str = Field(default="", exclude=True)
    review_status: Literal["PENDING", "VERIFIED_CLEAN", "HAS_FINDINGS", "SKIPPED"] = "PENDING"
    skip_reason: str = ""
    findings: list[FindingRecord] = Field(default_factory=list)


class PRMetadata(BaseModel):
    """Repository and commit metadata for the pull request."""
    pr_id: int
    commit_sha: str
    base_branch: str = "main"
    head_branch: str = ""
    author: str = ""


class BlackBoard(BaseModel):
    """Single source of truth representing the complete state of a PR review run."""
    meta: PRMetadata
    files: dict[str, FileRecord] = Field(default_factory=dict)
    global_findings: list[FindingRecord] = Field(default_factory=list)

    @property
    def all_findings(self) -> list[FindingRecord]:
        """Returns all findings across all files plus global findings."""
        file_findings = [f for file in self.files.values() for f in file.findings]
        return file_findings + self.global_findings

    @property
    def confirmed_findings(self) -> list[FindingRecord]:
        """Returns all findings that have reached CONFIRMED terminal status."""
        return [f for f in self.all_findings if f.final_status == "CONFIRMED"]

    @property
    def pending_files(self) -> list[FileRecord]:
        """Returns files waiting for review."""
        return [file for file in self.files.values() if file.review_status == "PENDING"]

    def save(self, path: str = "blackboard.json") -> None:
        """Serializes current blackboard state to disk atomically."""
        temp_path = f"{path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            f.write(self.model_dump_json(indent=2))
        os.replace(temp_path, path)

    @classmethod
    def load(cls, path: str = "blackboard.json") -> "BlackBoard":
        """Deserializes blackboard state from disk."""
        with open(path, "r", encoding="utf-8") as f:
            return cls.model_validate_json(f.read())
