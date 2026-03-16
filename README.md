# Agent

`Agent` 是一个基于 `pydantic_ai` 的批量代理执行框架，用来把一批项目任务交给主代理统一调度，再由单项目子代理逐个处理，并在执行过程中输出实时流式事件。

项目当前实现了以下核心能力：

- 主代理作为统一入口，负责启动批处理和汇总最终结果
- 批量处理工具持有确定性的项目循环，而不是把控制流交给大模型自由推理
- 子代理一次只处理一个项目，返回结构化结果
- 启动脚本负责生成任务 JSON 文件
- 流式事件发布器实时输出状态、思考摘要、工具调用和回答内容
- 可选加载 MCP 服务，为主代理和子代理注入额外工具能力

## Architecture

系统由以下模块组成：

- `MasterAgent`：顶层业务入口，负责启动批处理、汇总结果、输出最终回答
- `BatchProcessingTool`：确定性编排器，执行启动脚本、加载任务、循环处理项目
- `Subagent`：单项目处理代理，负责分析当前项目并返回结构化输出
- `StartupScriptAdapter`：运行外部启动脚本，读取任务文件路径和项目数量
- `TaskJsonLoader`：加载并校验任务 JSON
- `ResultStore`：保存每个项目的处理结果
- `SummaryComposer`：把结构化批量结果转换为最终汇总
- `StreamEventPublisher`：输出实时执行事件
- `MCPServerLoader`：从 JSON 配置中加载 MCP 服务

详细设计见 `SPEC.md`。

## Project Layout

```text
src/agent/
├── app/
│   ├── agents/
│   ├── models/
│   ├── services/
│   ├── tools/
│   └── main.py
├── config/
│   ├── agent.provider.example.toml
│   └── mcp.example.json
└── scripts/
    └── sample_startup.py

tests/
```

## Requirements

- Python `3.13+`
- Poetry
- 一个兼容 OpenAI API 的模型服务

## Installation

在项目根目录执行：

```bash
poetry install
```

## Configuration

### 1. LLM 配置

项目运行时需要一个 TOML 配置文件。你可以参考示例文件 `src/agent/config/agent.provider.example.toml`，创建本地配置文件：

```toml
[llm]
api_key = "your-api-key"
endpoint = "https://api.openai.com/v1"
model = "gpt-4.1-mini"
```

默认 CLI 参数使用 `src/agent/config/agent.toml`。

注意：`src/agent/config/agent.toml` 已被 `.gitignore` 忽略，适合作为本地私有配置文件，不要提交真实密钥。

### 2. MCP 配置（可选）

如需给代理注入 MCP 工具，可参考 `src/agent/config/mcp.example.json`：

```json
{
  "mcpServers": {
    "example-stdio-server": {
      "command": "uv",
      "args": ["run", "your-mcp-server-package"]
    },
    "example-http-server": {
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

运行时通过 `--mcp-config` 传入即可。

## Running Locally

项目提供了一个示例启动脚本 `src/agent/scripts/sample_startup.py`，它会生成一个临时任务 JSON 文件，里面包含两个示例项目。

使用 Poetry 运行：

```bash
poetry run python -m agent.app.main \
  --startup-command python3 src/agent/scripts/sample_startup.py \
  --config src/agent/config/agent.toml
```

如果要启用 MCP：

```bash
poetry run python -m agent.app.main \
  --startup-command python3 src/agent/scripts/sample_startup.py \
  --config src/agent/config/agent.toml \
  --mcp-config src/agent/config/mcp.example.json
```

### Common CLI Options

- `--startup-command`：必填，生成任务 JSON 的外部命令
- `--task-description`：顶层任务描述，默认是 `Process batch projects`
- `--global-rule`：可重复传入，作为全局规则下发给每个子代理
- `--config`：LLM TOML 配置路径
- `--mcp-config`：MCP JSON 配置路径

示例：

```bash
poetry run python -m agent.app.main \
  --startup-command python3 src/agent/scripts/sample_startup.py \
  --task-description "Review all projects and summarize risks" \
  --global-rule "Prefer concise outputs" \
  --global-rule "Call inspection tools before finalizing" \
  --config src/agent/config/agent.toml
```

## Output Behavior

- 流式事件输出到 `stderr`
- 最终汇总 JSON 输出到 `stdout`
- 事件按类别区分，包括 `thinking`、`tool_call`、`answer`、`status`、`error`

最终输出示例结构类似：

```json
{
  "batch_status": "partial",
  "overview": "Processed 2 projects: 1 succeeded, 1 failed.",
  "failed_projects": ["project-2"],
  "details": []
}
```

## Development Commands

- 安装依赖：`poetry install`
- 运行测试：`poetry run pytest`
- 代码检查：`poetry run ruff check .`
- 代码格式化：`poetry run ruff format .`

## Testing

当前测试重点覆盖：

- LLM 配置加载
- MCP 配置加载
- 启动与任务装载相关服务

运行测试：

```bash
poetry run pytest
```

## Design Notes

- 批量循环放在 `BatchProcessingTool` 中，保证执行路径确定、易测试
- 子代理被限制在单项目作用域内，避免承担批量控制职责
- 流式事件和业务结果分离，便于后续接入不同传输层
- MCP 服务是可选扩展，不影响默认运行路径

## Security

- 不要把真实 API key 提交到仓库
- 建议把本地模型配置保存在 `src/agent/config/agent.toml`
- 如需共享配置模板，请使用 `src/agent/config/agent.provider.example.toml`

## Roadmap

根据 `SPEC.md`，后续可继续扩展：

- 并行项目执行
- 断点恢复
- 持久化结果存储
- 更丰富的流式传输方式，如 SSE 或 WebSocket
- 多类型子代理调度

## License

仓库当前包含 `LICENSE` 文件，具体许可条款请直接查看该文件。
