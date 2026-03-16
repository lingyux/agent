"""用于本地运行的示例启动脚本，生成任务 JSON 文件。

本脚本模拟外部启动流程：在临时目录中创建包含示例项目数据的
JSON 文件，然后将引导信息（文件路径和项目数量）以 JSON 格式
输出到标准输出，供启动脚本适配器捕获和解析。
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path


def main() -> int:
    """创建示例任务文件并输出引导 JSON 到标准输出。

    生成两个示例项目：
    - project-1 (Alpha): 正常项目，包含 language 和 priority 字段
    - project-2 (Beta): 带 should_fail 标志的项目，用于测试失败处理

    Returns:
        进程退出码，0 表示成功。
    """
    # 示例任务数据：包含两个项目的列表
    tasks = [
        {
            "project_id": "project-1",
            "name": "Alpha",
            "payload": {"language": "python", "priority": "high"},
        },
        {
            "project_id": "project-2",
            "name": "Beta",
            "payload": {"language": "python", "should_fail": True},
        },
    ]
    # 在临时目录中创建任务 JSON 文件
    temp_dir = Path(tempfile.mkdtemp(prefix="agent-sample-"))
    task_file = temp_dir / "tasks.json"
    task_file.write_text(json.dumps(tasks), encoding="utf-8")
    # 构建引导信息并输出到标准输出，供适配器解析
    payload = {
        "json_file_path": str(task_file),
        "project_count": len(tasks),
    }
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
