"""Human-readable projections of evidence; never rewrite the underlying records."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from openrsi.evaluation.records.live import contained

OPERATIONS = {
    "python": "执行 Python cell",
    "python.execute": "执行 Python 控制代码",
    "knowledge.read": "读取 Skills / Lessons",
    "knowledge.write": "保存 Skills / Lessons",
    "knowledge.freeze": "冻结可转移知识",
    "shell.command": "执行 Shell 机器人命令",
    "robot.frame": "机器人训练帧",
    "observe": "获取场景观测",
    "execute": "执行机器人动作",
    "execute_motion": "执行规划的机器人路径",
    "episode_done": "检查任务是否结束",
    "result": "读取任务评分",
    "action_schema": "读取动作规范",
    "execution_trace": "读取执行轨迹",
    "view_env_state": "查看场景与机器人状态",
    "back_project": "像素反投影定位",
    "move_to": "移动机械臂",
    "set_gripper": "控制夹爪",
    "stabilize": "稳定目标物体",
    "place_in_bin": "放置物体",
    "pi0_pick": "VLA 抓取",
    "policy.run": "委托 VLA 执行子任务",
    "segment": "识别与分割目标",
    "read_text_file": "读取经验文件",
    "write_text_file": "保存经验文件",
    "list_dir": "浏览经验目录",
    "memory.inspect": "查看执行记忆",
    "agent.decide": "规划下一步操作",
    "predict_actions": "预测动作序列",
    "predict_action": "预测动作序列",
    "get_action": "获取策略动作",
    "update_obs": "更新策略观测",
    "finish": "结束模型会话",
    "screen": "检查执行风险",
    "judge": "判定是否需要干预",
    "execute_plan": "执行干预计划",
}
EVENTS = {
    "code_policy.cell": "Python cell 执行记录",
    "code_policy.primitives": "Cell 原语调用明细",
    "tool_results": "返回模型的执行反馈",
    "code_dialogue.assistant": "模型生成控制代码",
    "robot.transition": "机器人实际控制步",
    "robot_cells.measure": "图像几何测量",
    "robot_cells.goto": "通用位姿运动",
    "memory.images_trimmed": "裁剪模型图片窗口",
    "shell.session.started": "开始 Shell 模型会话",
    "shell.session.completed": "Shell 模型会话结束",
    "method.configured": "记录流程配置",
    "method.profile": "记录任务工具与提示",
    "method.finished": "流程执行结束",
    "method.failed": "流程执行异常",
    "code_dialogue.tool": "Python 工具执行反馈",
    "code_dialogue.request": "准备 Python 决策请求",
    "code_dialogue.response": "收到 Python 决策响应",
    "code_policy.capture": "采集初始观测与任务提示",
    "code_policy.dependencies": "记录策略依赖版本",
    "code_policy.result": "Python 策略进程结束",
    "motion.planned": "机器人路径规划完成",
    "motion.configured": "记录运动规划配置",
    "motion.stopped": "停止运动规划",
    "motion.summary": "汇总运动规划执行",
    "motion.failed": "运动规划失败",
    "memory.selected": "选择上下文记忆",
    "memory.appended": "写入执行记忆",
    "memory.finalized": "保存本次记忆",
    "episode.started": "开始轨迹",
    "capabilities.registered": "记录可用工具",
    "experience.snapshot": "记录经验库快照",
    "media.created": "保存轨迹视频",
    "media.unavailable": "视频未生成",
    "result.normalized": "整理实验结果",
    "execution.failed": "实验执行异常",
    "request.submitted": "向模型提交输入",
    "response.received": "收到模型响应",
    "observation.presented": "准备观测图像",
    "observation.received": "接收带步数的场景观测",
    "intervention.requested": "请求干预",
    "policy_window": "策略执行窗口",
    "screen": "执行风险筛查",
    "judgment": "干预判定",
    "repair": "执行修复",
    "verification": "复核修复效果",
    "step": "环境控制步",
}
ROLES = {
    "verifier": "执行验证",
    "coder": "代码规划",
    "operator": "规划",
    "planner": "规划",
    "screen": "筛查",
    "judge": "判定",
    "expert": "专家",
    "vla": "VLA",
    "policy": "策略",
    "executor": "执行",
    "environment": "环境",
    "primitives": "原语",
    "supervisor": "监督",
    "repair": "干预",
}


class EventPresentation:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.read = lru_cache(maxsize=16)(self._read)

    def _read(self, name, digest):
        path = contained(self.root, name)
        if not path.is_relative_to(self.root / "artifacts"):
            raise ValueError("Preview reference leaves artifacts")
        with path.open("rb") as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Preview exceeds 4 MiB")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Preview digest mismatch")
        return json.loads(raw) if path.suffix == ".json" else raw.decode()

    def value(self, ref):
        if isinstance(ref, dict) and "robot_ref" in ref:
            if ref.get("feature", "").startswith("observation.images."):
                return ref
            from openrsi.evaluation.records.training_records import dataset_cell

            return dataset_cell(self.root, ref)
        if isinstance(ref, dict) and any(
            isinstance(v, dict) and "robot_ref" in v for v in ref.values()
        ):
            return {k: self.value(v) for k, v in ref.items()}
        if isinstance(ref, dict) and ref.get("encoding") in {"json", "text"}:
            if ref.get("encoding") == "text" and "source_ref" in ref:
                return self.value(ref["source_ref"])
            return self.read(ref["artifact_ref"], ref["sha256"])
        return ref

    def images(self, value):
        found, seen = [], set()
        budget = [500]

        def visit(item, label="图像", depth=0):
            budget[0] -= 1
            if budget[0] < 0 or depth > 9 or len(found) >= 12:
                return
            if isinstance(item, dict):
                if "robot_ref" in item:
                    if item.get("feature", "").startswith("observation.images."):
                        key = (item["robot_ref"], item["frame"], item["feature"])
                        if key not in seen:
                            seen.add(key)
                            found.append({"reference": item, "label": label, "encoding": "lerobot"})
                    return
                if item.get("type") == "image" and isinstance(item.get("data"), dict):
                    reference = item["data"]
                    if reference.get("artifact_ref"):
                        transport = "raster" if reference.get("encoding") == "base64" else "base64"
                        add(reference, f"图像 {len(found) + 1}", transport)
                        return
                if item.get("artifact_ref"):
                    path = item["artifact_ref"]
                    if Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} or str(
                        item.get("header", "")
                    ).startswith(("data:image/png;", "data:image/jpeg;", "data:image/webp;")):
                        add(item, label, "raster")
                    # Only the explicit input/output roots are unwrapped; no history traversal.
                    return
                for key, child in item.items():
                    if key not in {"history", "memory", "trace", "settings", "schema", "tools"}:
                        visit(child, key if not key.isdigit() else label, depth + 1)
            elif isinstance(item, list):
                for i, child in enumerate(item[:32]):
                    visit(child, f"{label} {i + 1}", depth + 1)

        def add(ref, label, encoding):
            key = (ref["artifact_ref"], encoding)
            if key not in seen:
                seen.add(key)
                found.append({"reference": ref, "label": label, "encoding": encoding})

        visit(value)
        return found

    def describe(self, row):
        d, category = row["data"], row["category"]
        op, event = d.get("operation"), row["event"]
        title = OPERATIONS.get(op, EVENTS.get(event, op or event))
        summary, status = (
            "",
            {"call.started": "已发起", "call.completed": "已返回", "call.failed": "失败"}.get(
                event, "记录"
            ),
        )
        output = self.value(d.get("output_ref"))
        incoming = self.value(d.get("input_ref"))
        model = d.get("model") or d.get("settings", {}).get("model")
        content = None
        if event == "code_policy.primitives":
            content = {**d, "calls": self.value(d.get("calls"))}
        if op == "reset":
            title = "策略状态重置" if category == "policy" else "重置仿真场景"
            summary = (
                "清空策略内部状态，准备下一次预测；不重置仿真场景"
                if category == "policy"
                else "初始化本次任务的环境状态"
            )
        elif category == "llm" and op == "next":
            title = "LLM 规划下一步" if event == "call.started" else "收到规划结果"
            summary = "等待模型返回工具请求或最终答复"
            if isinstance(output, dict) and output.get("kind") == "call":
                tool = output.get("name", "工具")
                title = "请求工具 · " + OPERATIONS.get(tool, tool)
                summary = "模型已提出工具调用，执行结果由后续工具反馈记录"
            elif isinstance(output, dict) and output.get("kind") == "error":
                title, status = "模型会话异常", "失败"
        elif category == "llm" and op == "generate":
            title = {
                "screen": "LLM 风险筛查",
                "judge": "LLM 干预判定",
                "expert": "LLM 专家判定",
            }.get(row.get("role"), "LLM 生成决策")
        elif event == "sdk.event":
            method = d.get("method", "")
            payload = d.get("payload", {})
            item = payload.get("item", {})
            kind = item.get("type")
            if method == "thread/tokenUsage/updated":
                title = "模型用量更新"
                usage = payload.get("token_usage", {}).get("total", {})
                summary = (
                    f"累计输入 {usage.get('input_tokens', '—'):,} · 输出 {usage.get('output_tokens', '—'):,} tokens"
                    if all(isinstance(usage.get(k), int) for k in ("input_tokens", "output_tokens"))
                    else "更新模型报告的 token 用量"
                )
                content = usage
            elif method == "turn/completed":
                title = "模型会话轮次结束"
                terminal = payload.get("turn", {}).get("status")
                status = {"interrupted": "已中断", "completed": "已完成", "failed": "失败"}.get(
                    terminal, "已结束"
                )
                summary = "会话状态与 benchmark 的任务评分分别记录"
            elif kind == "mcpToolCall":
                tool = item.get("tool", "工具")
                title = "工具反馈 · " + OPERATIONS.get(tool, tool)
                status = "失败" if item.get("error") or item.get("status") == "failed" else "已返回"
                summary = "工具执行后返回给模型的实际反馈"
                content = {
                    "arguments": item.get("arguments"),
                    "result": item.get("result"),
                    "error": item.get("error"),
                }
            elif kind == "agentMessage":
                title, content = "模型说明", self.value(item.get("text"))
                summary = content[:220] if isinstance(content, str) else "模型返回的文字说明"
            elif kind == "userMessage":
                title, summary, content = (
                    "模型收到任务上下文",
                    "本轮会话提交给模型的输入",
                    item.get("content"),
                )
            elif kind == "reasoning":
                title, content = "模型推理状态", item.get("summary")
                summary = "SDK 未提供可展示的推理摘要" if not content else "模型公开的推理摘要"
            else:
                title, summary = "模型会话更新", "未识别的 SDK 通知，原始类型见开发详情"
        if op in {"predict_actions", "predict_action", "get_action"} and isinstance(output, list):
            summary = f"预测 {len(output)} 步动作，实际执行步数以环境回执为准"
        if isinstance(incoming, dict) and not summary:
            summary = str(
                incoming.get("instruction")
                or incoming.get("path")
                or incoming.get("text_prompt")
                or ""
            )[:220]
        step = None
        if isinstance(output, dict):
            step = output.get("step", output.get("final_step"))
            if "executed" in output:
                summary = (
                    f"请求 {output.get('requested', '—')} 步，实际执行 {output['executed']} 步"
                )
        if step is None:
            step = d.get("step", d.get("step_count"))
        if event == "call.failed":
            summary = d.get("error_type", "调用失败，查看详情定位原因")
        if not summary and isinstance(d.get("reason"), str):
            summary = d["reason"][:220]
        image_value = output if output is not None else incoming if incoming is not None else d
        if category == "benchmark" and event == "observation.received":
            record = self.value(d.get("record"))
            if isinstance(record, dict):
                step = record.get("step")
                image_value = record
        if category == "benchmark" and event == "robot.transition":
            record = self.value(d.get("next_observation"))
            if isinstance(record, dict):
                step = record.get("step")
                image_value = record
        images = self.images(image_value)
        observation = (
            category == "benchmark"
            and (
                (op == "observe" and event == "call.completed" and step is not None)
                or event in {"observation.received", "robot.frame", "robot.transition"}
            )
            and bool(images)
        )
        extra = {}
        if category == "benchmark" and event == "robot.transition":
            extra["observations"] = []
            for key in ("observation", "next_observation"):
                record = self.value(d.get(key))
                if isinstance(record, dict) and record.get("step") is not None:
                    extra["observations"].append(
                        {"step": record["step"], "images": self.images(record)}
                    )
        if event == "code_policy.cell":
            requested = self.value(d.get("requested_images"))
            extra["cell"] = {
                "number": d.get("number"),
                "code": self.value(d.get("code")),
                "before": d.get("step_before"),
                "after": d.get("step_after"),
                "stdout": self.value(d.get("output")),
                "error": self.value(d.get("error")),
                "stopped": d.get("stopped"),
                "restarted": d.get("restarted"),
                "calls": self.value(d.get("calls")),
                "images": self.images(requested),
                "image_count": len(requested) if isinstance(requested, list) else None,
                "images_known": "requested_images" in d,
                "image_kind": "requested",
            }
        if event == "tool_results":
            receipt = self.value(d.get("record"))
            if isinstance(receipt, dict):
                extra["cell_receipt"] = {
                    "call_id": receipt.get("call_id"),
                    "number": receipt.get("cell"),
                }
                result = self.value(receipt.get("output"))
                source = self.value(receipt.get("input"))
                if (
                    receipt.get("tool") == "python"
                    and isinstance(result, dict)
                    and isinstance(source, dict)
                ):
                    returned = self.value(receipt.get("returned_images"))
                    extra["cell"] = {
                        "number": result.get("cell"),
                        "code": self.value(source.get("code")),
                        "stdout": self.value(result.get("stdout")),
                        "stderr": self.value(result.get("stderr")),
                        "error": self.value(result.get("exception")),
                        "value": self.value(result.get("value")),
                        "stopped": result.get("episode_finished"),
                        "call_id": receipt.get("call_id"),
                        "images": self.images(returned),
                        "image_count": len(returned) if isinstance(returned, list) else None,
                        "images_known": "returned_images" in receipt,
                        "image_kind": "returned",
                    }
        return {
            **extra,
            "title": title,
            "summary": summary,
            "status": status,
            "role": ROLES.get(row.get("role"), row.get("role")),
            "model": model,
            "step": step,
            "images": images,
            "observation": observation,
            "content": content,
        }
