# PR Sentinel (v3)

Automated GitHub Pull Request review agent combining zero-token deterministic triage (Gitleaks) with an **Adversarial Reviewer-Defender Pipeline** and **Tribunal Adjudication** powered by local LLMs (Ollama) and Tree-sitter AST.

## Architecture

```mermaid
flowchart TD
    GH([GitHub PR Webhook]) --> Webhook["FastAPI Server (202 Accepted)"]

    subgraph L1["Layer 1: Deterministic Triage (< 30ms)"]
        Webhook --> Gitleaks["Gitleaks Diff Scan & Redaction"]
        Gitleaks -->|Secret| FastPath["Fast-Path CONFIRMED Secret"]
        Gitleaks --> PathTriage["Path Triage: Skip Docs, Lockfiles, Images"]
        FastPath --> BB[(In-Memory Blackboard)]
        PathTriage --> BB
    end

    subgraph L2["Layer 2: Reviewer (Prosecutor)"]
        BB -->|PENDING Files| Reviewer["Semantic Reviewer: Diff Analysis"]
        Reviewer --> Accusation["Emit (file, line, accusation)"]
        Accusation --> MarkDef["Mark NEEDS_DEFENSE"]
        MarkDef --> BB
    end

    subgraph L3["Layer 3: Defender (Author Agent)"]
        BB -->|NEEDS_DEFENSE| InjectScope["Python Pre-Injects AST Scope"]
        InjectScope --> Defender["Defender Agent (1-Turn Evaluation)"]
        Defender -.->|Optional Import Check| ExtAPI["Targeted GitHub Fetch (Max 2)"]
        Defender -->|Concede| ConfirmedDef["Mark CONFIRMED"]
        Defender -->|Refute| Rebuttal["Rebuttal Evidence"]
        ConfirmedDef --> BB
    end

    subgraph L4["Layer 4: Judge (Arbiter Tribunal)"]
        Rebuttal --> Judge["Impartial Judge Model (Silent Bias on Tie)"]
        Judge -->|Keep| ConfirmedJudge["Mark CONFIRMED + 1-Sentence Fix"]
        Judge -->|Drop| DroppedJudge["Mark DROPPED (Zero-Noise)"]
        ConfirmedJudge --> BB
        DroppedJudge --> BB
    end

    subgraph L5["Completion Gate & Layer 5: Delivery"]
        BB --> Gate{"Gate: All Files Done & 0 Pending?"}
        Gate -->|Pass| Render["Render Consolidated Markdown Summary"]
        Render --> Publish["Post Fresh PR Timeline Comment & Advisory Status"]
    end

    Publish --> PR([PR Updated & Green])
```

## Key Capabilities

* **Adversarial Noise Elimination**: Reviewer finds candidate bugs $\to$ Defender cross-examines with Tree-sitter AST enclosing scope $\to$ Arbiter Judge drops ambiguous issues under a **Silent Bias**.
* **Zero-Token Secret Gate**: Native Gitleaks pipe scanning catches exposed credentials in $< 30$ms, redacting diffs before any LLMs run.
* **1-Turn Fast-Path Defense**: Pre-injects full enclosing function scope ($\pm$ AST boundary) so ~80% of defenses resolve in a single request without tool overhead.
* **Diff-Hash Multi-Commit Caching**: Unchanged files reuse cached verdicts with 0 LLM calls on Commit $N+1$; touched files trigger fresh reviews with touch-scoped resolution.
* **Consolidated Timeline Reporting**: Delivers all confirmed findings in a single clean summary comment, ensuring authors receive active notifications.

## Prerequisites

* **Python**: 3.11+
* **Gitleaks**: Installed in `PATH` (`brew install gitleaks`)
* **Ollama**: Running locally with `qwen2.5-coder:7b` (or any OpenAI-compatible API)
* **GitHub Token**: Personal Access Token with `pull_requests:write`

## Documentation

* [Architecture Specification](docs/architecture.md): Living system snapshot and data schemas.
* [Decisions Log](docs/decisions.md): Architecture Decision Records (ADRs).
* [Roadmap & Tasks](docs/todo.md): v3 implementation roadmap.
* [Important Notes](docs/important_note.md): Key concepts and operational lessons.
