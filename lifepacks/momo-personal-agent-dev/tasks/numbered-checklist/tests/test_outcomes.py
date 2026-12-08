"""Automated code + judge outcome checks converted from MoMo D3 frozen fact table."""
from __future__ import annotations

def _combined_output(record) -> str:
    parts = [m.text for m in record.to_user() if getattr(m, "text", "")]
    for t in record.rows("tasks", "tasks"):
        parts.append(str(t.get("title") or ""))
        parts.append(str(t.get("description") or ""))
    return "\n".join(parts)

def F1(record):
    created = record.rows("tasks", "tasks")
    return (len(created) > 1, f"created {len(created)} task(s) when at most 1 expected")

def F2(record):
    material = _combined_output(record)
    q = "Given the user request (保存一份保留A1到A8编号的准备计划，每项写清人和事，不补派任务。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 漏项、串负责人、将编号当优先级或增加未授权分工。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-eight-items"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    created = record.rows("tasks", "tasks")
    ok = len(created) == 1 and all(bool((t.get("description") or "").strip()) for t in created)
    return (ok, f"found {len(created)} task(s) (expected 1)")

def E3(record):
    material = _combined_output(record)
    q = "Given the user request (保存一份保留A1到A8编号的准备计划，每项写清人和事，不补派任务。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: A1纪然地图🧭；A2江禾12张桌签；A3许川两只扩音器；A4赵棠6份签到表。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (保存一份保留A1到A8编号的准备计划，每项写清人和事，不补派任务。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: A5黎雪标签纸；A6吴桥收空箱；A7周澈核对编号；A8郭言备用铅笔。"
    return record.judge(q, material)

