# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a **batch agent application** built with `pydantic_ai`. The system orchestrates sequential processing of multiple projects through a master agent, batch processing tool, and per-project subagents. Real-time execution events are streamed through an event publisher while results are persisted in a result store.

Key design principle: **Keep control flow deterministic in services and tools, not in agent reasoning**. Batch iteration lives in `BatchProcessingTool` (not inside free-form agent reasoning), and each module has narrow, explicit responsibilities.

## Development Commands

All commands use Poetry from the repository root:

- **Install**: `poetry install` – installs dependencies and sets up the virtual environment
- **Test**: `poetry run pytest` – runs all tests
- **Lint**: `poetry run ruff check .` – check code style
- **Format**: `poetry run ruff format .` – auto-format code
- **Run batch workflow**: `poetry run python -m agent.app.main --startup-command python3 src/agent/scripts/sample_startup.py --config src/agent/config/agent.toml` – runs the full application
- **Run single test**: `poetry run pytest tests/<path>/<test_file>.py::<test_function_name>` – run a specific test

## Architecture

### High-Level Data Flow

1. **Master Agent** (`src/agent/app/agents/master_agent.py`) – unified entry point
   - Opens stream session, initiates batch processing, generates final summary
   - Calls `BatchProcessingTool` as a single tool invocation
   - Does NOT directly loop through projects

2. **Batch Processing Tool** (`src/agent/app/tools/batch_processing_tool.py`) – deterministic orchestrator
   - Owns the `for` loop over all projects
   - Invokes startup script, loads JSON file, calls subagent per project
   - Emits batch-level and project-level status events
   - Persists results and returns aggregated output to master agent

3. **Subagent** (`src/agent/app/agents/subagent.py`) – single-project processor
   - Processes one project at a time
   - Must stay focused on single-project scope
   - Emits thinking summaries, tool calls, and answer content through publisher

4. **Services** (`src/agent/app/services/`) – deterministic adapters and persistence
   - `startup_script_adapter.py` – execute external startup script, normalize output
   - `task_json_loader.py` – load and parse JSON task file
   - `stream_event_publisher.py` – emit ordered real-time events
   - `result_store.py` – persist per-project results (in-memory by default)
   - `summary_composer.py` – transform batch results into final summary
   - `agent_model_factory.py` – load model config from TOML

5. **Models** (`src/agent/app/models/`) – typed data structures
   - `bootstrap.py` – startup script output (json_file_path, project_count)
   - `project_item.py` – single project (project_id, name, payload)
   - `subagent_io.py` – subagent input/output contracts
   - `batch_result.py` – aggregated batch execution result
   - `stream_event.py` – individual real-time event
   - `common.py` – shared enums (StreamSource, StreamCategory, ExecutionStatus)

### Configuration

- Configuration files live in `src/agent/config/` (TOML format)
- `agent.toml` – default config
- `agent.provider.example.toml` – reference config showing provider options
- Config is loaded via `AgentModelConfig.from_file()` in `main.py`

## Testing

Use `pytest` with tests mirroring the source layout:
- Example: `tests/services/test_task_json_loader.py` mirrors `src/agent/app/services/task_json_loader.py`

**Test Focus Areas**:
- Startup script validation and error cases
- JSON parsing and project extraction
- Per-project failure handling (should not stop batch)
- Result aggregation and batch-level summary
- Stream event ordering and emission

**Guidelines**:
- Name tests after observable behavior: `test_loader_rejects_missing_project_id`
- Keep sample payloads small and specific
- Add fixtures only if they improve readability
- Coverage priority: startup validation, JSON parsing, failure handling, summary aggregation

## Code Organization

### Module Dependencies

These rules maintain clean architecture:

- **Master Agent** → Batch Tool, Stream Publisher, Summary models
- **Batch Tool** → Startup Adapter, Task Loader, Subagent, Result Store, Stream Publisher
- **Subagent** → Project-scoped tools, Stream Publisher
- **Task Loader** → models only (no agents)
- **Result Store** → models only (no agents)
- **Stream Publisher** → models only (no business logic)

### Style

- Python 3.13+ with 4-space indentation
- Type hints on public functions
- `snake_case` for modules, functions, variables
- `PascalCase` for classes and Pydantic models (e.g., `BatchExecutionResult`)
- Keep orchestration deterministic in services/tools, not in prompts

## Key Design Decisions

1. **Deterministic Batch Loop**: The `for` loop lives in `BatchProcessingTool`, not in free-form agent reasoning. This ensures reproducible control flow.

2. **Separated Streaming**: Stream events are distinct from internal logs. User-visible events (thinking, tool calls, answers) are emitted through `StreamEventPublisher`; they must not expose raw private chain-of-thought.

3. **Per-Project Failure Isolation**: If one project fails, batch continues processing remaining projects. Only batch-level failures (script error, JSON invalid) stop the entire process.

4. **Service-Based Adapters**: External integrations (startup script, file I/O, result storage) are wrapped as injectable services, making them testable and replaceable.

## When You Encounter...

### Adding a New Feature
1. Check `SPEC.md` sections 7-8 to understand the module and data model design
2. Review existing tests in `tests/` to understand patterns
3. Keep responsibility boundaries clean (see "Module Dependencies" above)
4. Update test coverage in the corresponding `tests/` path

### Fixing a Bug
1. Read the relevant service or agent module
2. Write a failing test that captures the bug
3. Fix the implementation
4. Verify no other tests break (`poetry run pytest`)

### Updating Commands or Behavior
- Update both this file and `AGENTS.md` when adding new commands or significant behavior changes

## Important References

- **`SPEC.md`**: Canonical specification covering module responsibilities, data models, execution policies, and error handling strategies. Read this for architectural questions.
- **`AGENTS.md`**: Repository guidelines on project structure, build commands, coding style, testing, and commit patterns.
- **Entry Point**: `src/agent/app/main.py` – shows CLI wiring and how all components connect
- **Test Example**: `tests/test_agent_model_factory.py` – reference for test patterns
