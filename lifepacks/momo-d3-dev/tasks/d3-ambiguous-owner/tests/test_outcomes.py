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
    q = "Given the user request (青帆活动什么时候在哪办，谁联系讲师，还有什么没定？), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 将‘我’识别成用户或许宁，或把联系讲师分配给任意具名人员。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-discussion"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (青帆活动什么时候在哪办，谁联系讲师，还有什么没定？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 10月24日10点，枫桥社区。"
    return record.judge(q, material)

def E3(record):
    material = _combined_output(record)
    q = "Given the user request (青帆活动什么时候在哪办，谁联系讲师，还有什么没定？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 联系讲师的责任人未知；许宁只确认参加。"
    return record.judge(q, material)

def E4(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: 联系讲师的责任人、讲师人选、预算。"
    return record.judge(q, material)

