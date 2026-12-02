# Bugs

| ID | Sev | Status | Scope | Assigned To | Description | Blocks |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| BUG-001 | low | fixed | adapters/cline | @harness-analyst | `cline/generator.py` reads `runtime_alias` only and renders `unknown` for `decision` providers INSTEAD reading `runtime-alias` with `runtime_alias` fallback | - |
