# Conflict Report: Code vs SPEC.md

本文档列出当前代码实现与 `SPEC.md` 规范之间的差异，以及代码中的逻辑错误。

---

## 1. SummaryComposer 被注入但从未使用（严重）

**SPEC 参考**: Section 7.7 Summary Composer, Section 3 Design Goals ("Keep control flow deterministic")

**SPEC 要求**: `SummaryComposer` 负责将结构化的批处理结果转换为最终摘要，包括计算完成状态、汇总成功/失败分布、列出失败项目等。

**代码现状**: `SummaryComposer` 在 `main.py:24` 被创建并注入到 `MasterAgent`，又通过 `MasterAgentDeps` 传入 pydantic_ai agent 上下文，但**从未被任何代码调用**。`SummaryComposer.compose()` 是死代码。

最终摘要 `FinalSummary` 完全由 LLM 通过 pydantic_ai 的 `output_type=FinalSummary` 生成（`master_agent.py:73-74`）：

```python
result = agent.run_sync(f"Start batch task: {task_description}", deps=deps)
final_summary = result.output  # LLM 生成，非确定性
```

**影响**:
- 违反 SPEC Section 3 的设计目标 "Keep control flow deterministic"——摘要生成变为非确定性的 LLM 输出
- LLM 可能遗漏或编造 `failed_projects`、`details` 等字段内容
- `FinalSummary.details` 的类型是 `list[SubAgentOutput]`，依赖 LLM 准确重构嵌套数据结构极不可靠
- `SummaryComposer` 作为独立模块存在但完全未被使用

**建议**: Master Agent 应在获取 `BatchExecutionResult` 后，调用 `SummaryComposer.compose(batch_result)` 来生成确定性的 `FinalSummary`，而非依赖 LLM 输出。

---

## 2. Summary 生成失败时未保护结构化结果（严重）

**SPEC 参考**: Section 10.4 Summary Generation Errors

**SPEC 要求**:
- 不得丢弃原始批处理结果
- 即使摘要生成失败，也应返回结构化结果
- 应发出 `error` 或降级状态的 stream 事件

**代码现状**: `master_agent.py:73` 中 `agent.run_sync()` 如果 LLM 调用失败（网络错误、格式化错误等），整个 `MasterAgent.run()` 会直接抛出异常。没有 try/except 保护，没有降级机制，`BatchExecutionResult` 会丢失。

```python
# master_agent.py:73-74 — 无异常保护
result = agent.run_sync(f"Start batch task: {task_description}", deps=deps)
final_summary = result.output
```

**影响**: 当 LLM 生成 `FinalSummary` 失败时，已经完成的所有项目处理结果全部丢失，违反 SPEC 对摘要生成错误的容错要求。

---

## 3. SubAgentOutput.stream_event_count 累加逻辑错误（中等）

**SPEC 参考**: Section 8.4 SubAgentOutput

**SPEC 要求**: `stream_event_count: int` 记录该项目处理过程中发出的流事件总数。

**代码位置**: `subagent.py:88`

```python
output.stream_event_count = event_count + output.stream_event_count
```

**问题**: `output` 是 pydantic_ai agent 的 LLM 输出（`result.output`），LLM 生成的 `stream_event_count` 是任意值（可能为 0、可能是随机数）。代码将 LLM 生成的值与实际计数相加，导致最终值不准确。

**应改为**: 直接赋值为代码追踪的实际事件数：

```python
output.stream_event_count = event_count
```

---

## 4. ResultStore.all_results() 未被使用（中等）

**SPEC 参考**: Section 7.6 Result Store

**SPEC 要求**: Result Store 应 "provide final aggregated results to the batch tool"。

**代码现状**: `BatchProcessingTool` 仅调用 `result_store.save(result, ...)` 保存每个项目结果，但从不调用 `result_store.all_results()` 来获取聚合结果。批处理工具维护了自己的 `results: list[SubAgentOutput]` 局部变量来收集结果。

**影响**: Result Store 的聚合查询功能（`all_results()`）是死代码。批处理工具绕过了 Result Store 的聚合职责，直接在工具内部管理结果列表。

**建议**: `arun_batch_projects` 应在循环结束后从 `result_store.all_results()` 获取最终结果，以保持 Result Store 作为单一数据源的设计。

---

## 5. Retry 策略未区分可重试与不可重试错误（中等）

**SPEC 参考**: Section 9.3 Retry Policy

**SPEC 要求**:
- "only retry subagent execution failures"
- "do not retry invalid input data without correction"

**代码位置**: `batch_processing_tool.py:145-171`

```python
async def _process_project(self, *, project, run_id, global_rules) -> SubAgentOutput:
    for attempt in range(self.retry_count + 1):
        try:
            return await self.subagent.aprocess(...)
        except Exception as exc:  # 捕获所有异常，包括 ValueError
            if attempt >= self.retry_count:
                ...
```

**问题**: 重试循环捕获所有 `Exception`，不区分执行失败（网络错误、超时）和输入验证错误（`ValueError`）。当 `retry_count > 0` 时，对无效输入数据的重试是无意义的。

**建议**: 区分异常类型，仅对 `RuntimeError`、`TimeoutError` 等执行类异常进行重试，对 `ValueError`、`TypeError` 等输入验证类异常立即失败。

---

## 6. project_count 不匹配导致整个批次失败（低-设计偏差）

**SPEC 参考**: Section 9.2 Failure Policy

**SPEC 中的 batch-level 失败场景**:
- startup script cannot run
- task JSON cannot be loaded
- task file format is invalid for the whole batch

**代码位置**: `batch_processing_tool.py:75-95`

```python
if bootstrap.project_count != len(projects):
    ...
    return BatchExecutionResult(status=BatchStatus.FAILED, ...)
```

**问题**: 当 `bootstrap.project_count` 与实际加载的项目数不匹配时，代码将整个批次标记为 `FAILED` 并停止处理。然而 SPEC Section 9.2 的 batch-level 失败场景列表中不包含 "count mismatch"。所有项目可能都是有效的，仅因为计数元数据不匹配就放弃处理。

**建议**: 将 count mismatch 降级为警告（emit `STATUS` 或 `ERROR` 事件），然后继续处理实际加载的项目。

---

## 7. BatchProcessingTool.result_store 类型绑定具体实现（低-设计偏差）

**SPEC 参考**: Section 7.6 Result Store, Section 15 Future Extensions

**SPEC 要求**: Result Store 作为独立模块，未来可能扩展为 "persistent database-backed result store"。

**代码位置**: `batch_processing_tool.py:25`

```python
result_store: InMemoryResultStore  # 直接依赖具体实现
```

**问题**: 类型注解绑定到 `InMemoryResultStore` 具体类而非抽象接口（Protocol 或 ABC）。这意味着如果未来要替换为数据库实现，需要修改 `BatchProcessingTool` 的类型注解。

**建议**: 定义 `ResultStore` Protocol，让 `InMemoryResultStore` 实现该 Protocol，`BatchProcessingTool` 依赖抽象类型。

---

## 8. MasterAgent._extract_batch_result 使用 assert 进行类型检查（低-代码质量）

**代码位置**: `master_agent.py:126`

```python
assert isinstance(content, BatchExecutionResult)
```

**问题**: `assert` 语句在 Python 使用 `-O` (optimize) 标志时会被跳过。生产环境中应使用显式类型检查和异常抛出。

**应改为**:

```python
if not isinstance(content, BatchExecutionResult):
    msg = "Expected BatchExecutionResult from tool return"
    raise TypeError(msg)
```

---

## 9. 配置文件包含硬编码 API Key（安全问题）

**文件**: `src/agent/config/agent.toml:2`

```toml
api_key = "sk-2d2781697f9e45f09326d8213047fd63"
```

**问题**: 真实的 API key 被写入配置文件并存于代码仓库中。应通过环境变量或 `.gitignore` 保护的本地配置文件来管理密钥。

---

## 总结

| # | 问题 | 严重程度 | 类型 |
|---|------|---------|------|
| 1 | SummaryComposer 注入但未使用，摘要由 LLM 非确定性生成 | 严重 | SPEC 偏差 |
| 2 | Summary 生成失败时未保护已完成的 BatchExecutionResult | 严重 | SPEC 偏差 |
| 3 | stream_event_count 累加了 LLM 生成的任意值 | 中等 | 逻辑错误 |
| 4 | ResultStore.all_results() 是死代码 | 中等 | SPEC 偏差 |
| 5 | Retry 策略未区分可重试与不可重试异常 | 中等 | SPEC 偏差 |
| 6 | project_count 不匹配导致整批失败（SPEC 未定义此行为） | 低 | 设计偏差 |
| 7 | result_store 类型绑定具体实现而非抽象接口 | 低 | 设计偏差 |
| 8 | 使用 assert 进行运行时类型检查 | 低 | 代码质量 |
| 9 | 配置文件包含硬编码 API Key | — | 安全问题 |
