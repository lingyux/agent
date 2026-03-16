# Agent System Specification

## 1. Document Purpose

This document defines the functional specification for an agent system built with `pydantic_ai`.

The system contains:

- one `Master Agent` as the unified entry point
- one `Batch Processing Tool` invoked by the master agent
- one `Subagent` for single-project processing
- one startup script used to generate a task JSON file
- one `Stream Event Publisher` used to emit real-time output
- one `MCP Server Loader` used to load external tool servers via MCP protocol

The goal is to process multiple projects described in a JSON file returned by the startup script, handle them one by one through the subagent, stream user-visible execution output in real time, and finally produce a batch summary through the master agent.

This document focuses on module boundaries, responsibilities, data flow, streaming behavior, and execution behavior. It does not include implementation code.

## 2. Scope

### 2.1 In Scope

- startup task preparation
- JSON task loading
- sequential project processing
- subagent invocation per project
- batch result collection
- final summary generation
- failure recording and recoverable execution design
- real-time streaming of user-visible thinking summaries
- real-time streaming of tool call events
- real-time streaming of answer content
- optional MCP server integration for external tool capabilities

### 2.2 Out of Scope

- concrete prompt wording
- concrete model provider selection
- deployment design
- UI design
- distributed scheduling
- concurrent execution implementation
- exposing raw private chain-of-thought

## 3. Design Goals

- Keep control flow deterministic.
- Keep agent responsibilities narrow and explicit.
- Use `pydantic_ai` for intelligent processing, not for low-level loop control.
- Make each module independently testable.
- Ensure future support for retry, resume, and parallel processing.
- Expose meaningful real-time execution progress to the caller.
- Separate user-visible stream events from internal logs.

## 4. Architecture Overview

The system uses a hybrid design:

- the `Master Agent` is the business entry point and final summarizer
- the `Batch Processing Tool` contains the deterministic `for` loop
- the `Subagent` handles one project at a time
- the startup script is an external preparation step
- the `Stream Event Publisher` emits real-time events to the caller
- result storage is separated from agent logic
- the `MCP Server Loader` optionally loads external tool servers from a JSON config file; loaded MCP servers are passed to both the master agent and subagent as `toolsets`, extending their available tools at runtime

This means the master agent does not directly perform iterative reasoning over all projects. Instead, it calls one orchestration tool, the tool executes the batch process in deterministic code, and all user-visible streaming output is emitted through a dedicated event layer.

## 5. Main Processing Flow

1. An upstream caller sends a task request to the `Master Agent`.
2. The `Master Agent` initializes a stream session.
3. The `Master Agent` emits a high-level status event indicating that batch execution is starting.
4. The `Master Agent` invokes the `Batch Processing Tool`.
5. The `Batch Processing Tool` runs the startup script and emits status events for script start and completion.
6. The startup script returns:
   - the path of a generated JSON file
   - the number of projects to process
7. The `Batch Processing Tool` loads the JSON file and parses all project items.
8. The `Batch Processing Tool` emits a batch-progress event with the total project count.
9. The `Batch Processing Tool` loops through all projects.
10. For each project, the tool invokes the `Subagent`.
11. During project processing, the `Subagent` emits:
   - user-visible thinking summary events
   - tool call started and completed events
   - answer content delta events
12. The `Subagent` returns a structured result for that project.
13. The tool persists each project result and updates the batch status.
14. After all projects are processed, the tool returns the collected results to the `Master Agent`.
15. The `Master Agent` emits the final answer stream and completion event.
16. The `Master Agent` generates the final summary and returns it to the caller.

## 6. Sequence Diagram

```mermaid
sequenceDiagram
    participant U as User / Caller
    participant M as Master Agent
    participant T as Batch Processing Tool
    participant S as Startup Script
    participant J as Task JSON
    participant A as Subagent
    participant P as Stream Event Publisher
    participant R as Result Store

    U->>M: Submit batch task
    M->>P: open_stream(run_id)
    M->>P: emit(status: batch_started)
    M->>T: run_batch_projects()
    T->>P: emit(status: startup_started)
    T->>S: Execute script
    S-->>T: json_file_path, project_count
    T->>P: emit(status: startup_completed)
    T->>J: Load task file
    J-->>T: project list
    T->>P: emit(status: project_count_loaded)

    loop for each project
        T->>A: process(project_i)
        A->>P: emit(thinking)
        A->>P: emit(tool_call_started)
        A->>P: emit(tool_call_completed)
        A->>P: emit(answer_delta)
        A-->>T: project result
        T->>R: Save project result
        R-->>T: saved
        T->>P: emit(status: project_completed)
    end

    T-->>M: all project results
    M->>P: emit(answer_final)
    M->>P: emit(status: batch_completed)
    M-->>U: final summary
```

## 7. Module Design

### 7.1 Master Agent

#### Purpose

Acts as the unified business entry point. It is responsible for interpreting the task, triggering batch execution, managing the top-level stream lifecycle, and producing the final batch-level summary.

#### Responsibilities

- receive the top-level task request
- validate whether batch processing should start
- initialize and close the stream session
- emit top-level status events
- invoke the `Batch Processing Tool`
- interpret batch results returned by the tool
- generate a final business summary
- emit final answer content and completion events
- expose final success and failure information to the caller

#### Non-Responsibilities

- directly iterating through projects
- directly reading the JSON file
- directly executing subagent loops
- low-level retry handling
- owning per-project tool execution details

#### Input

- task description from caller
- optional global rules or processing constraints

#### Output

- final batch summary
- aggregate status
- failed project list
- optional recommended next actions
- stream session metadata

### 7.2 Batch Processing Tool

#### Purpose

Acts as the deterministic batch orchestrator. It is called by the master agent and owns the full `for` loop over all projects.

#### Responsibilities

- execute the startup script
- validate script return values
- load and parse the JSON file
- iterate over all projects
- invoke the subagent once per project
- emit batch-level and project-level status events
- capture success and failure for each item
- persist per-project results
- return batch-level structured output to the master agent

#### Non-Responsibilities

- final natural-language batch summary generation
- business-level interpretation for end users
- exposing raw private reasoning

### 7.3 Startup Script Adapter

#### Purpose

Provides a stable integration layer between the batch tool and the external startup script.

#### Responsibilities

- execute the external script
- normalize raw script output
- validate required fields
- convert script output into a typed bootstrap result
- emit startup lifecycle status events through the stream publisher

### 7.4 Task JSON Loader

#### Purpose

Loads the task file returned by the startup script and converts it into typed project objects.

#### Responsibilities

- read the JSON file
- validate JSON structure
- parse project records
- convert records into typed internal models

### 7.5 Subagent

#### Purpose

Processes one project item at a time and returns a structured result.

#### Responsibilities

- understand the assigned project context
- perform the required single-project reasoning or generation
- call project-scoped tools if needed
- emit user-visible thinking summary events
- emit tool call start and completion events
- emit answer content delta events
- produce a structured project result

#### Non-Responsibilities

- batch iteration
- global progress management
- final batch summary
- cross-project scheduling
- exposing raw internal chain-of-thought

#### Design Notes

The subagent should be strongly constrained to single-project scope. It should not know about the total number of projects or attempt to control global workflow.

### 7.6 Result Store

#### Purpose

Stores per-project processing results and exposes aggregate batch data.

#### Responsibilities

- persist project result immediately after processing
- store success, failure, and metadata
- optionally store stream transcript references or event counts
- provide final aggregated results to the batch tool

### 7.7 Summary Composer

#### Purpose

Transforms structured batch outputs into a final summary for external consumption.

#### Responsibilities

- compute overall completion status
- summarize success and failure distribution
- list failed project ids or reasons
- generate readable final output for the caller

### 7.8 Stream Event Publisher

#### Purpose

Provides a single abstraction for emitting ordered, real-time output events to the caller.

#### Responsibilities

- open and close stream sessions
- assign ordered event identifiers
- emit `thinking`, `tool_call`, `answer`, `status`, and `error` events
- attach run-level and project-level metadata
- ensure event ordering per run
- isolate transport details from agent logic

#### Non-Responsibilities

- deciding business logic
- persisting core batch results
- generating final summaries

### 7.9 MCP Server Loader

#### Purpose

Loads external MCP (Model Context Protocol) tool server configurations from a JSON file and returns initialized server instances that can be injected into agents as additional toolsets.

#### Responsibilities

- read and validate the MCP JSON config file
- delegate parsing to `pydantic_ai.mcp.load_mcp_servers()`
- return a typed list of MCP server instances (stdio, streamable HTTP, or SSE)
- raise `FileNotFoundError` when the config file does not exist
- raise `ValidationError` when the JSON format is invalid

#### Non-Responsibilities

- managing MCP server lifecycle (startup/shutdown is handled by `pydantic_ai` internally during `agent.run()`)
- deciding which tools to expose to agents
- agent logic or business orchestration

#### Integration

MCP servers are optional. When provided via the `--mcp-config` CLI argument:

1. `MCPServerLoader.load()` returns a list of MCP server instances
2. The list is passed to both `MasterAgent` and `Subagent` constructors
3. Each agent passes the servers to `pydantic_ai.Agent(toolsets=...)` during agent construction
4. `pydantic_ai` automatically manages MCP server startup and shutdown within `agent.run()` / `agent.run_sync()`

When no `--mcp-config` is provided, agents operate with their built-in tools only, preserving full backward compatibility.

## 8. Data Model Design

### 8.1 BootstrapResult

Fields:

- `json_file_path: str`
- `project_count: int`

### 8.2 ProjectItem

Fields:

- `project_id: str`
- `name: str`
- `payload: dict`

### 8.3 SubAgentInput

Fields:

- `project: ProjectItem`
- `global_rules: list[str] | None`
- `run_id: str | None`

### 8.4 SubAgentOutput

Fields:

- `project_id: str`
- `status: success | failed | partial`
- `summary: str`
- `response_text: str | None`
- `artifacts: list[str]`
- `error_message: str | None`
- `stream_event_count: int`

### 8.5 BatchExecutionResult

Fields:

- `total_count: int`
- `success_count: int`
- `failed_count: int`
- `results: list[SubAgentOutput]`
- `status: success | partial | failed`
- `execution_errors: list[str]`
- `stream_session_id: str | None`

### 8.6 StreamEvent

Fields:

- `event_id: str`
- `run_id: str`
- `project_id: str | None`
- `source: master_agent | batch_tool | subagent | startup_script_adapter`
- `category: thinking | tool_call | answer | status | error`
- `name: str`
- `content: str | None`
- `tool_name: str | None`
- `tool_args: dict | None`
- `tool_result_summary: str | None`
- `timestamp: datetime`

### 8.7 FinalSummary

Fields:

- `batch_status: str`
- `overview: str`
- `failed_projects: list[str]`
- `details: list[SubAgentOutput]`

## 9. Execution Policies

### 9.1 Processing Mode

The first version should use sequential execution.

### 9.2 Failure Policy

Failure of one project should not stop the entire batch unless the failure is unrecoverable at the batch level.

Per-project failure examples:

- subagent processing error
- invalid project payload
- downstream tool failure

Batch-level failure examples:

- startup script cannot run
- task JSON cannot be loaded
- task file format is invalid for the whole batch

### 9.3 Retry Policy

The design should reserve a retry hook at the project level.

Recommended initial behavior:

- default retry count set to `0` or `1`
- only retry subagent execution failures
- do not retry invalid input data without correction

### 9.4 Idempotency

Each project should be identifiable by `project_id`.

If resume support is added later, the system should be able to skip already completed items by checking persisted results.

### 9.5 Streaming Policy

The system should stream three user-visible content classes:

- `thinking`: concise reasoning summaries, plans, or current intent visible to the user
- `tool_call`: tool invocation start and completion, including tool name and summarized input/output
- `answer`: natural-language answer chunks or deltas intended for the user

Rules:

- stream events must preserve per-run order
- `thinking` events must be safe summaries, not raw private chain-of-thought
- `tool_call` events should include structured metadata when available
- `answer` events may be emitted incrementally and should reconstruct the final answer text
- streaming failure must not discard the final structured batch result

## 10. Error Handling Design

### 10.1 Startup Script Errors

System behavior:

- stop batch processing
- return a batch-level failure
- expose the startup error to the master agent
- emit an `error` stream event

### 10.2 JSON Read Errors

System behavior:

- stop batch processing
- return a batch-level failure
- mark task source as invalid
- emit an `error` stream event

### 10.3 Single Project Errors

System behavior:

- capture the error as part of `SubAgentOutput`
- persist the failed result
- continue with the next project
- emit a project-scoped `error` stream event

### 10.4 Summary Generation Errors

System behavior:

- do not discard raw batch results
- return structured results even if final natural-language summary generation fails
- emit a final `error` or degraded-status stream event

### 10.5 Streaming Errors

System behavior:

- record stream transport or emission failures separately from batch business failures
- continue processing if the core batch pipeline is still healthy
- return the final structured result even when part of the stream is missing

## 11. Logging, Observability, and Streaming

The system should record the following internal events:

- startup script execution started and completed
- task JSON path received
- total project count loaded
- subagent invocation per project
- per-project success or failure
- batch completion summary
- stream session opened and closed
- stream event emission success and failure

Suggested metadata:

- `run_id`
- `project_id`
- `event_id`
- `status`
- `category`
- start time
- end time
- error message

Note: logs are internal observability records. Stream events are caller-facing outputs. They must not be treated as the same interface.

## 12. Recommended Project Structure

```text
agent/
├─ app/
│  ├─ agents/
│  │  ├─ master_agent.py
│  │  └─ subagent.py
│  ├─ tools/
│  │  └─ batch_processing_tool.py
│  ├─ services/
│  │  ├─ startup_script_adapter.py
│  │  ├─ task_json_loader.py
│  │  ├─ result_store.py
│  │  ├─ summary_composer.py
│  │  ├─ stream_event_publisher.py
│  │  └─ mcp_server_loader.py
│  ├─ models/
│  │  ├─ bootstrap.py
│  │  ├─ project_item.py
│  │  ├─ subagent_io.py
│  │  ├─ batch_result.py
│  │  └─ stream_event.py
│  └─ main.py
├─ config/
│  ├─ agent.toml
│  └─ mcp.example.json
└─ SPEC.md
```

## 13. Module Dependency Rules

- `Master Agent` may depend on `Batch Processing Tool`, `Stream Event Publisher`, `MCP Server Loader`, and summary-related models.
- `Batch Processing Tool` may depend on:
  - `Startup Script Adapter`
  - `Task JSON Loader`
  - `Subagent`
  - `Result Store`
  - `Stream Event Publisher`
- `Subagent` may depend on project-scoped tools, `Stream Event Publisher`, and `MCP Server Loader`.
- `Task JSON Loader` must not depend on the agents.
- `Result Store` must not depend on agent logic.
- `Stream Event Publisher` must not depend on business orchestration logic.
- `MCP Server Loader` must depend only on `pydantic_ai.mcp` types; it must not depend on agents or business logic.

## 14. Why This Design Is Recommended

This design is recommended because it balances `pydantic_ai` strengths with deterministic application control while adding a clear caller-facing stream interface.

- The master agent remains useful as the intelligent entry and summary layer.
- The batch tool keeps execution stable by owning the loop.
- The subagent stays focused and reusable.
- The stream publisher isolates real-time output concerns from business logic.
- The system can later evolve to support retries, resume, parallelism, and richer transports without redesigning the core boundaries.

## 15. Future Extensions

Possible future enhancements:

- parallel project execution
- resumable execution
- persistent database-backed result store
- project prioritization
- multiple subagent types selected by project category
- graph-based workflow for more complex branching
- SSE or WebSocket-based stream transports
- replayable stream transcripts

## 16. Final Decision Summary

The adopted design is:

- `Master Agent` as the unified entry and final summarizer
- `Batch Processing Tool` as the deterministic batch orchestrator
- `Startup Script Adapter` for script execution and normalization
- `Task JSON Loader` for typed task loading
- `Subagent` for single-project processing
- `Result Store` for per-project result persistence
- `Stream Event Publisher` for ordered real-time output
- `MCP Server Loader` for optional external tool server integration

The `for` loop belongs inside the batch processing tool, not inside free-form master-agent reasoning. Real-time output must include user-visible thinking summaries, tool-call events, and answer content, but must not expose raw private chain-of-thought. MCP servers are optionally loaded from a JSON config file and injected into agents as `toolsets`; their lifecycle is managed by `pydantic_ai` internally.

This is the preferred design baseline for implementation with `pydantic_ai`.
