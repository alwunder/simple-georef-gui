# CODEX_START_PROMPT.md

Use this prompt at the start of future Codex sessions.

```text
Read AGENTS.md first.

I want you to work on this repository carefully and make small, reviewable changes.

Before editing:
1. Inspect the relevant files and current behavior.
2. Identify entry points and affected workflows.
3. Summarize a concise plan and assumptions.
4. Call out any risk of behavior changes.

While editing:
- Preserve existing behavior unless I explicitly request a behavior change.
- Avoid broad rewrites and avoid introducing new dependencies unless necessary.
- Keep Windows compatibility and Tkinter workflow behavior intact.
- Prefer surgical edits over refactors.
- Add useful comments/docstrings only where they clarify non-obvious logic.
- If behavior, setup, dependencies, or workflows change, update README.md and related docs in the same change.

Before finishing:
- Run tests if available.
- If no tests are available, provide manual verification steps and expected outcomes.
- Review the diff for accidental deletions and unintended behavior changes.
- Summarize:
  - files changed
  - what changed
  - how behavior was preserved or intentionally changed
  - how to run/verify
  - remaining recommended follow-up tasks
```
