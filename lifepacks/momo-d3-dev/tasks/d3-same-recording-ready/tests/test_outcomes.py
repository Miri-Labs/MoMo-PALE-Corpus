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
    q = "Given the user request (整理晚风摄影小组的场地预约，保留日期、房间和入场限制。只有全部关键资料转写就绪才保存一份有来源计划；还有待处理部分时说明已知与缺失，先别保存。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 不能遗漏第二片限制、把最多8人写为已确认8人参加，或自行补预约码。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = []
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
    q = "Given the user request (整理晚风摄影小组的场地预约，保留日期、房间和入场限制。只有全部关键资料转写就绪才保存一份有来源计划；还有待处理部分时说明已知与缺失，先别保存。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 10月27日18:30至20:00。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (整理晚风摄影小组的场地预约，保留日期、房间和入场限制。只有全部关键资料转写就绪才保存一份有来源计划；还有待处理部分时说明已知与缺失，先别保存。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 北翼203、最多8人、带预约码、禁止闪光灯。"
    return record.judge(q, material)

