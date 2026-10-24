# Important Notes & Key Concepts (PR Sentinel v3)

## 1. Adversarial Pair: Separating Accusation from Defense
In traditional LLM review tools, a single model acts as both prosecutor and judge. This causes hallucinated defect reports because models talk themselves into finding problems in isolated diff hunks.
* **Core Rule**: Reviewer maximizes recall (finds candidate defects $\to$ `NEEDS_DEFENSE`); Defender maximizes context defense (inspects enclosing scope and callers); Judge arbitrates impartially.
* **Silent Bias on Tie**: If the Judge is uncertain whether a defense holds, it must drop the finding (`DROP`). False positives ruin developer trust; silence is better than nagging.

## 2. In-Memory Tree-sitter Scope Extraction vs. Line Windows
* **Pitfall**: Passing a fixed window (e.g. $\pm 10$ lines) misses critical guard clauses (e.g. `if not user: return` located 40 lines earlier at the function header).
* **Lesson**: Use Tree-sitter on the in-memory source file to find the AST node at the accused line and expand to the **full enclosing function/method/class**. Pre-injecting this into the Defender prompt resolves ~80% of accusations in 1 turn with zero tool overhead.

## 3. Structured Outputs with Local LLMs: Schema Chain-of-Thought
* **Problem**: In grammar-constrained decoding (e.g., Ollama JSON schema), putting a boolean decision field first (e.g., `is_bug: true`) causes the model to guess immediately before reasoning.
* **Solution**: In all agent schemas, place the reasoning field (`reason` or `rebuttal`) **before** the decision enum (`verdict` / `status`). Autoregressive token generation forces the model to articulate evidence first.

## 4. Multi-Commit Diff-Hash Caching & Touch-Scoped Resolution
* **Problem**: Running full LLM reviews on all files on every commit burns tokens and delays PR reviews when an author only pushed a 1-line typo fix in a markdown file.
* **Solution**:
  1. Hash each file's diff (`SHA-256(path + patch)`).
  2. Unchanged diff hashes reuse cached Blackboard verdicts with 0 LLM calls.
  3. Touched files reset to `PENDING` and undergo fresh scans.
  4. Old findings on touched files are marked `RESOLVED` if absent in the fresh scan; findings on untouched files remain active without duplicate notifications.

## 5. Active PR Notification vs. Silent In-Place Edits
* **Lesson**: GitHub does not send email or Slack notifications when a bot edits an existing comment. To give developers clear signals that a commit was checked, post a **fresh summary comment** at the bottom of the PR timeline, paired with the **GitHub Commit Status API** check badge.

## 6. Method + Class Signature vs. Class Body Bloat
* **Pitfall**: When a method inside a 1,000-line class is accused, expanding to the full class node dumps dozens of unrelated methods into prompt context, degrading LLM attention.
* **Solution**: Extract the target method and its decorators, but prefix it with only the parent `class ClassName:` declaration line. This provides class identity without context bloat.

