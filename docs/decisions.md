# Architecture & Technical Decision Log

## ADR-001: Choice of Primary Language — TypeScript / Node.js
* **Date**: 2026-09-19
* **Decision**: Use TypeScript on Node.js as the primary language and runtime for PR Sentinel.
* **Alternatives Considered**: Python.
* **Rationale**:
  - TypeScript provides static typing, reducing runtime bugs in complex webhook payloads and data structures.
  - First-class support for GitHub's Octokit SDK and Node-based webhook ecosystems.
  - Enables shared language and type definitions between backend services and any future dashboard frontend.
* **Trade-offs**: AI and vector database libraries are slightly more nascent/fragmented in the JS ecosystem compared to Python, but official SDKs exist for all major LLMs and vector stores.
