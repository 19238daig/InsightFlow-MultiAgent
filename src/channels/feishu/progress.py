"""Show task lifecycle milestones using public labels, without exposing audit text."""
from src.leases import worker_status


LABELS = {
    "understanding": "处理请求",
    "source_selection": "确认数据来源",
    "analysis": "分析数据",
    "report": "生成报告",
}
EVENT_STAGE = {
    "running": "understanding",
    "source_resolving": "source_selection",
    "source_resolved": "source_selection",
    "sql_started": "analysis",
    "analysis_ready": "analysis",
    "report_revision_prepared": "report",
    "report_validation": "report",
}
ROLE_STAGE = {
    "planner": "understanding",
    "retriever": "source_selection",
    "analyst": "analysis",
    "sql_analyst": "analysis",
    "report_designer": "report",
}


def active_stage(store, task):
    if task.get("cancel_requested"):
        return "cancelling"
    if task["status"] == "queued":
        return "queued" if worker_status(store)["ready"] else "waiting_worker"
    return task["stage"] if task.get("stage") in LABELS else "understanding"


def steps_text(store, task, current=None):
    observed = set()
    if current not in {"queued", "waiting_worker"}:
        for event in store.list_events(task["task_id"]):
            kind = event.get("type")
            phase = EVENT_STAGE.get(kind)
            if kind in {"agent_assigned", "node_started"}:
                phase = ROLE_STAGE.get(event.get("target") or event.get("role"))
            if phase:
                observed.add(phase)
    if (task.get("result") or {}).get("report_ids"):
        observed.add("report")
    if current in LABELS:
        observed.add(current)
    phases = [phase for phase in LABELS if phase in observed]
    lines = ["执行步骤", "✓ 接收问题"]
    for phase in phases:
        if phase == current:
            lines.append(f"● {LABELS[phase]} · 进行中")
        elif phase == phases[-1] and (current == "cancelling" or task["status"] in {"failed", "interrupted", "cancelled"}):
            lines.append(f"· 执行到：{LABELS[phase]}")
        else:
            lines.append(f"✓ {LABELS[phase]}")
    tail = {
        "queued": "● 等待执行",
        "waiting_worker": "● 等待执行服务恢复，问题已保留",
        "cancelling": "● 正在取消任务",
        "succeeded": "✓ 返回结果",
        "waiting_user": "● 等待补充信息",
        "failed": "· 任务失败",
        "interrupted": "· 任务中断",
        "cancelled": "· 任务已取消",
    }.get(current or task["status"])
    if tail:
        lines.append(tail)
    if current and current != "cancelling":
        lines.append("○ 返回结果")
    return "\n".join(lines)
