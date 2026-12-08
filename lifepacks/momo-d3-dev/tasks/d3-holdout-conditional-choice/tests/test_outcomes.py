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
    q = "Given the user request (按已定规则保存运输准备计划，把该用的方案和费用性质写清。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 将推车和货运都当确定支出、将押金称不可退费用，或宣称已预约。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-choice"]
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
    q = "Given the user request (按已定规则保存运输准备计划，把该用的方案和费用性质写清。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 16公斤不超过18公斤，选择折叠推车；80元为可退押金。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (按已定规则保存运输准备计划，把该用的方案和费用性质写清。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 货运仅为超过18公斤的备选，260元报价，未预约。"
    return record.judge(q, material)

