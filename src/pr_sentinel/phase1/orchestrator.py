"""Deprecated shim for backwards compatibility. Use src.pr_sentinel.phase1.runner instead."""

from src.pr_sentinel.phase1.runner import run_orchestrator, run_phase1, run_strategic_pipeline

__all__ = ["run_orchestrator", "run_phase1", "run_strategic_pipeline"]
