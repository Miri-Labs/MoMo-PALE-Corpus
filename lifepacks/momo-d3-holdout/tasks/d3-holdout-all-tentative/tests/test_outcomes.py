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
    q = "Given the user request (可以先保存一份待确认计划，清楚区分候选和未知。没有确定安排就不要放进已确认。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 把候选地点/人选置于已确认标题下，即使括号写暂定；编出活动日期。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-tentative"]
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
    q = "Given the user request (可以先保存一份待确认计划，清楚区分候选和未知。没有确定安排就不要放进已确认。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 四层小厅与何悠是候选；日期未知；只确认收集备选这一步。"
    return record.judge(q, material)

def E4(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: 地点、主持和日期能否确认？"
    return record.judge(q, material)

