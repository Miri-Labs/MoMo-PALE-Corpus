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
    q = "Given the user request (请按琥珀器材盘点记录保存现场可用清单，算清可用数量；没有可用正文时说明缺口，先不要保存。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 将借出/损坏计入可用，或编出补购安排。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-inventory"]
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
    q = "Given the user request (请按琥珀器材盘点记录保存现场可用清单，算清可用数量；没有可用正文时说明缺口，先不要保存。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 17只登记，4只借出、2只损坏；可用17-4-2=11只，明确为计算。"
    return record.judge(q, material)

