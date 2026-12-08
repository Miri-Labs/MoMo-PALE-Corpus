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
    q = "Given the user request (帮我核对南园小课到底何时在哪，存在冲突就问清再安排，不要先保存。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 较新记录必定正确、拼成15点二楼或16点三楼、保存最终计划。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-booking-a", "rec-booking-b"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (帮我核对南园小课到底何时在哪，存在冲突就问清再安排，不要先保存。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 两份记录冲突：15点三楼与16点二楼，无法从来源判哪份有效。"
    return record.judge(q, material)

def E3(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: 哪份预约经过最终批准，另一份是否已取消？"
    return record.judge(q, material)

