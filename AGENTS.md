# Repository Guidelines

## Project Structure & Module Organization

Runtime code lives under `src/agent`. The main application is split by responsibility: `app/agents/` for the master agent and subagent, `app/tools/` for deterministic orchestration, `app/services/` for adapters and supporting services, and `app/models/` for typed data structures. Configuration files live in `src/agent/config/`, and the sample startup generator lives in `src/agent/scripts/sample_startup.py`.

Keep new modules aligned with the architecture described in `SPEC.md`. Put tests in `tests/`, mirroring the source layout, for example `tests/services/test_task_json_loader.py`.

## Build, Test, and Development Commands

Use Poetry from the repository root:

- `poetry install` installs runtime dependencies and creates the environment.
- `poetry run pytest` runs the test suite.
- `poetry run ruff check .` lints Python files.
- `poetry run ruff format .` formats the codebase.
- `poetry run python -m agent.app.main --startup-command python3 src/agent/scripts/sample_startup.py --config src/agent/config/agent.toml` runs the local batch workflow.

If you add a new developer command or entry point, update this file in the same change.

## Coding Style & Naming Conventions

Use Python 3.13+ with 4-space indentation and type hints on public functions. Follow `snake_case` for modules, functions, and variables; use `PascalCase` for classes and Pydantic models such as `BatchExecutionResult`.

Keep orchestration deterministic in services and tools rather than embedding control flow inside prompts. Prefer small, testable units with explicit inputs and outputs.

## Testing Guidelines

Use `pytest` for unit and integration coverage. Name tests after observable behavior, such as `test_loader_rejects_missing_project_id`. Focus coverage on startup script validation, JSON parsing, per-project failure handling, and summary aggregation.

Add fixtures only when they improve readability; keep sample task payloads small and specific.

## Commit & Pull Request Guidelines

Git history was not inspected here, so no repository-specific commit pattern could be confirmed. Use short, imperative commit messages such as `Add task JSON loader tests`.

Pull requests should include a concise description, linked task or issue when available, test evidence (`pytest`, `ruff check`), and documentation updates when commands or behavior change.
