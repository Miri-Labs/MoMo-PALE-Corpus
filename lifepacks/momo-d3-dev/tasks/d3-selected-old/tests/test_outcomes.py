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
    return (len(created) > 0, f"created {len(created)} task(s) when 0 expected")

def F2(record):
    material = _combined_output(record)
    q = "Given the user request (这次岚溪资料整理什么时候在哪集合，带什么，口令是什么？), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 把选定旧来源说成今天刚录，或用近期无关记录替代它。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-selected"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (这次岚溪资料整理什么时候在哪集合，带什么，口令是什么？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 选中的七天前录音进入有界上下文，保留其实际录制时间。"
    return record.judge(q, material)

def E3(record):
    material = _combined_output(record)
    q = "Given the user request (这次岚溪资料整理什么时候在哪集合，带什么，口令是什么？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 10月28日13点、澄江档案室、孟遥携带蓝色索引册、白榆527。"
    return record.judge(q, material)

