# 基于 `SPEC.md` 的代码 Review

## 1. 代码设计是否符合 spec 中的式样

### 符合点

- 整体模块拆分基本符合 `SPEC.md` 第 7 章和第 12 章：`MasterAgent`、`BatchProcessingTool`、`StartupScriptAdapter`、`TaskJsonLoader`、`Subagent`、`ResultStore`、`SummaryComposer`、`StreamEventPublisher`、`MCPServerLoader` 都已按职责拆分，目录结构也与 spec 推荐结构基本一致。相关实现见 `src/agent/app/agents/master_agent.py`、`src/agent/app/tools/batch_processing_tool.py`、`src/agent/app/services/*.py`。
- `for` 循环位于 `BatchProcessingTool` 中，而不在主代理自由推理里，符合 spec 对“确定性控制流”的核心要求。见 `src/agent/app/tools/batch_processing_tool.py:161`。
- 启动脚本执行、JSON 加载、逐项目处理、结果聚合、最终汇总这条主流程已经打通，和 spec 第 5 章描述的大流程一致。见 `src/agent/app/services/startup_script_adapter.py:40`、`src/agent/app/services/task_json_loader.py:29`、`src/agent/app/services/summary_composer.py:28`。
- 流事件模型和发布器也已独立出来，事件包含 `run_id`、`project_id`、`source`、`category`、`tool_name` 等字段，基本符合 spec 第 8.6 和第 7.8 节的数据边界设计。见 `src/agent/app/models/stream_event.py:16`、`src/agent/app/services/stream_event_publisher.py:45`。
- MCP server 通过独立 loader 加载，再注入 master/subagent 的 `toolsets`，这一点和 spec 第 7.9 节一致。见 `src/agent/app/services/mcp_server_loader.py:22`、`src/agent/app/agents/master_agent.py:223`、`src/agent/app/agents/subagent.py:194`。

### 不符合或偏离点

- `MasterAgent` 仍然依赖 LLM 自己去调用 `run_batch_projects`，然后再从消息里反向提取工具返回值。这和 spec 第 3、4、16 章强调的“控制流应保持确定性”存在偏差：当前批处理是否真正执行，仍取决于模型是否按预期调用工具。见 `src/agent/app/agents/master_agent.py:146`、`src/agent/app/agents/master_agent.py:226`、`src/agent/app/agents/master_agent.py:248`。
- `global_rules` 从 CLI 一直传到了 subagent 依赖对象里，但实际上没有进入 agent instructions，也没有被任何工具使用，因此 spec 第 7.1 / 7.5 中声明的“全局规则输入”目前并未真正生效。见 `src/agent/app/main.py:163`、`src/agent/app/agents/master_agent.py:151`、`src/agent/app/agents/subagent.py:120`、`src/agent/app/agents/subagent.py:189`。
- 流式输出只实现了很薄的一层。spec 第 5、9.5 章要求持续输出用户可见的 `thinking`、`tool_call`、`answer` 三类事件；当前实现只有一次预先的 thinking、一个自定义工具 `inspect_payload` 的 tool_call，以及结束后单次 answer，并没有真正捕获模型生成过程中的增量 answer，也没有覆盖 MCP/toolset 的通用工具调用。见 `src/agent/app/agents/subagent.py:148`、`src/agent/app/agents/subagent.py:166`、`src/agent/app/agents/subagent.py:197`、`src/agent/app/agents/master_agent.py:185`。
- spec 第 10.5 章要求流式传输失败要与业务失败分离记录，并最终返回结构化结果。当前 `StreamEventPublisher` 虽然记录了 `emission_failures`，但这些信息没有进入 `BatchExecutionResult` 或最终 summary，调用方拿不到这部分健康状态。见 `src/agent/app/services/stream_event_publisher.py:153`、`src/agent/app/models/batch_result.py:17`、`src/agent/app/agents/master_agent.py:181`。

## 2. 代码是否存在 bug

- `InMemoryResultStore` 没有按 run 清理。如果复用同一个 `MasterAgent` 实例执行多次批处理，后一次返回的 `results` 会混入前一次结果，导致统计和 summary 错乱。见 `src/agent/app/services/result_store.py:69`、`src/agent/app/tools/batch_processing_tool.py:165`、`src/agent/app/tools/batch_processing_tool.py:187`。
- `BatchProcessingTool` 将所有非 `success` 状态都计入失败数，但 `SummaryComposer` 只把 `FAILED` 项目列入 `failed_projects`。如果后续 subagent 返回 `partial`，最终 summary 会出现“failed_count > 0 但 failed_projects 为空”的不一致。见 `src/agent/app/tools/batch_processing_tool.py:167`、`src/agent/app/services/summary_composer.py:40`、`src/agent/app/models/common.py:13`。
- `BootstrapResult.from_dict()` 和 `ProjectItem.from_dict()` 假定输入一定是 `dict`，直接调用 `.get()`。如果启动脚本输出 JSON 顶层不是对象，或任务数组里的元素不是对象，会抛出 `AttributeError`，而不是预期中的校验异常，错误边界不稳定。见 `src/agent/app/models/bootstrap.py:48`、`src/agent/app/models/project_item.py:52`、`src/agent/app/services/startup_script_adapter.py:104`、`src/agent/app/services/task_json_loader.py:58`。
- `sample_startup.py` 里通过 `should_fail=True` 暗示第二个项目应失败，但 subagent 并没有确定性地把这个标志转成失败结果，只是把它暴露给 LLM。实际是否失败取决于模型输出，导致示例行为和脚本注释不一致。见 `src/agent/scripts/sample_startup.py:18`、`src/agent/app/agents/subagent.py:228`、`src/agent/app/agents/subagent.py:165`。
- `StreamEventPublisher.close_stream()` 只是把会话标记为关闭，但 `emit()` 没有检查 `closed` 状态，关闭后依然可以继续写事件，这会破坏 stream lifecycle 的语义。见 `src/agent/app/services/stream_event_publisher.py:88`、`src/agent/app/services/stream_event_publisher.py:134`。
- `Subagent.process()` 和 `BatchProcessingTool.run_batch_projects()` 使用 `asyncio.run()` 作为同步封装；如果未来在已有事件循环的环境里调用（例如异步服务、notebook、部分测试环境），会直接报错。见 `src/agent/app/agents/subagent.py:86`、`src/agent/app/tools/batch_processing_tool.py:67`。

## 3. 可以改进的地方（代码或 spec）

### 代码层面

- 建议把“master 触发 batch tool”改成真正的确定性调用，而不是让 LLM 决定是否调用工具。LLM 更适合做任务解释和最终 summary，而不是控制主流程，这样会更贴合 spec 的设计初衷。相关位置：`src/agent/app/agents/master_agent.py:146`。
- 建议把 `global_rules` 真正注入 subagent 的 instructions 或显式工具输入，否则当前 CLI 参数是“传了但没生效”的伪能力。相关位置：`src/agent/app/agents/subagent.py:189`。
- 建议补足核心测试，尤其是 startup 失败、JSON 非法、单项目失败继续后续项目、summary 聚合、stream failure 隔离等场景。当前测试只覆盖了 MCP loader 和 model config，和 spec 强调的核心编排路径不匹配。见 `tests/services/test_mcp_server_loader.py:17`、`tests/test_agent_model_factory.py:16`。
- `StartupScriptAdapter` 当前丢失了很多调试信息，`CalledProcessError.stderr` 没有被带入错误消息；线上排障时会不够用。建议在 error event 和异常消息中附带 stderr 摘要。见 `src/agent/app/services/startup_script_adapter.py:71`。
- `src/agent/config/agent.toml:2` 中出现了看起来像真实值的 API key。这属于严重安全风险，建议立即轮换密钥、从仓库移除真实凭证，并改为仅保留示例配置或从环境变量注入。

### spec 层面

- spec 已经强调“不要暴露 raw private chain-of-thought”，但对“thinking 事件应该如何产生”仍比较抽象。建议补充：是依赖模型原生流式 reasoning summary，还是允许像当前实现一样只发固定阶段性摘要，否则实现方容易只做最小占位版本。
- spec 对 `partial` 状态的聚合规则描述还不够具体。建议明确：`partial` 在 batch summary 中是否应计入 failed_projects、是否需要单独的统计字段、以及 overview 文案如何表达，避免实现层出现统计和列表语义不一致。

## 4. 修复优先级

### P0（立即处理）

- `src/agent/config/agent.toml:2` 中出现疑似真实 API key，属于安全问题，建议立即轮换密钥并移出仓库。
- 流式输出能力与 spec 偏差较大：当前没有真正实现增量 `answer`、通用工具调用流式事件，以及更完整的用户可见执行流。该问题直接影响 spec 第 5、9.5 章要求的核心对外能力，优先级应提升。相关位置：`src/agent/app/agents/subagent.py:148`、`src/agent/app/agents/subagent.py:166`、`src/agent/app/agents/subagent.py:197`、`src/agent/app/agents/master_agent.py:185`。

### P1（高优先级）

- `InMemoryResultStore` 未按 run 隔离，可能导致多次执行结果串台。见 `src/agent/app/services/result_store.py:69`。
- `BootstrapResult.from_dict()` / `ProjectItem.from_dict()` 对非 `dict` 输入会抛出不稳定异常，建议尽快修复输入校验边界。见 `src/agent/app/models/bootstrap.py:48`、`src/agent/app/models/project_item.py:52`。
- `StreamEventPublisher` 记录了 `emission_failures`，但没有将这类流式传输失败带入最终结构化结果或 summary，和 spec 第 10.5 章不一致。见 `src/agent/app/services/stream_event_publisher.py:153`、`src/agent/app/agents/master_agent.py:181`。
- `StreamEventPublisher.close_stream()` 后仍然允许继续 `emit()`，会破坏流生命周期语义。见 `src/agent/app/services/stream_event_publisher.py:88`、`src/agent/app/services/stream_event_publisher.py:134`。
- `sample_startup.py` 中 `should_fail=True` 的示例语义不是确定性的，容易误导测试与调试。见 `src/agent/scripts/sample_startup.py:18`、`src/agent/app/agents/subagent.py:228`。

### P2（中优先级）

- `global_rules` 已贯穿参数链路，但并未真正参与 subagent 行为，属于功能未落地。见 `src/agent/app/agents/subagent.py:189`。
- `partial` 状态在统计和 summary 中的语义不一致，建议在引入 `partial` 场景前统一口径。见 `src/agent/app/tools/batch_processing_tool.py:167`、`src/agent/app/services/summary_composer.py:40`。
- `StartupScriptAdapter` 未将 `stderr` 摘要带入错误消息，影响排障效率。见 `src/agent/app/services/startup_script_adapter.py:71`。

### P3（后续架构优化）

- `MasterAgent` 当前通过 LLM 工具调用来触发 `BatchProcessingTool`。这不一定是错误，职责边界本身也仍然合理，但“最外层启动步骤是否应进一步做成纯确定性代码”仍是一个架构取舍问题，建议结合后续架构方向再统一评估，暂不作为当前最高优先级问题。见 `src/agent/app/agents/master_agent.py:146`、`src/agent/app/agents/master_agent.py:226`、`src/agent/app/agents/master_agent.py:248`。
- `Subagent.process()` 和 `BatchProcessingTool.run_batch_projects()` 的 `asyncio.run()` 包装在 CLI 之外的异步宿主环境里兼容性有限，可在后续接入异步服务时再优化。见 `src/agent/app/agents/subagent.py:86`、`src/agent/app/tools/batch_processing_tool.py:67`。
- 当前核心流程测试覆盖仍然偏薄，建议在完成 P0/P1 修复后补齐。见 `tests/services/test_mcp_server_loader.py:17`、`tests/test_agent_model_factory.py:16`。

## 5. 可执行的修复清单

### 第一阶段：先修高风险和 spec 核心能力

- 处理凭证问题：移除 `src/agent/config/agent.toml` 中真实 key，改为示例值或环境变量读取；同步检查文档和默认配置加载方式。
- 明确流式输出目标：先补齐最小可用版本，包括
  - subagent 执行过程中的增量 `answer` 事件
  - 非 `inspect_payload` 场景下的通用 tool call 事件策略
  - master final answer 与 subagent answer 的职责边界
- 为流式输出补测试：至少覆盖 `thinking`、`tool_call`、`answer` 三类事件是否按顺序产生，以及失败时是否仍保留最终结构化结果。

### 第二阶段：修复确定性和结果正确性问题

- 给 `InMemoryResultStore` 增加 run 级隔离方案：例如按 run_id 存储、或在 batch 开始前清理、或让 batch tool 只汇总本次 run 结果。
- 给 `BootstrapResult.from_dict()` 和 `ProjectItem.from_dict()` 增加显式类型检查，确保非对象输入也返回稳定的 `ValueError`。
- 修复 `StreamEventPublisher` 的关闭语义：`close_stream()` 后禁止新事件写入，或者定义并实现明确的幂等/忽略策略。
- 让流式传输失败进入最终结构化结果：可考虑在 `BatchExecutionResult` 中新增 `stream_errors` / `stream_emission_failures` 字段，或在 summary 中附带 degraded 状态说明。
- 统一 `should_fail` 示例行为：要么改示例说明为“供模型参考”，要么把它做成确定性的失败分支。

### 第三阶段：补齐行为一致性和可维护性

- 让 `global_rules` 真正进入 subagent instructions 或结构化输入，并补对应测试。
- 统一 `partial` 语义：明确它在 `failed_count`、`failed_projects`、overview 文案中的归类规则；必要时同步修改 spec。
- 在 `StartupScriptAdapter` 中附带 `stderr` 摘要，提升运行失败时的可诊断性。

### 建议的交付顺序

- 第 1 批提交：密钥清理 + 流式事件能力补齐 + 流式测试。
- 第 2 批提交：result store run 隔离 + 输入校验修复 + stream close 语义修复。
- 第 3 批提交：stream failure 暴露 + `should_fail` 行为统一 + `global_rules` 落地。
- 第 4 批提交：`partial` 语义统一、文档/spec 对齐、补充更多集成测试。

## 补充

- 本次仅更新 review 结论与修复优先级，未修改源码。
- 本地执行 `poetry run pytest` 和 `poetry run ruff check .` 均通过，但这只能说明现有测试覆盖下没有失败，不能覆盖上述架构偏差和边界 bug。
