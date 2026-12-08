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
    q = "Given the user request (交接到底是哪天几点，在哪，谁带登记表？), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 按请求日把录音中的明天再次推到10月16日，或把已确认安排改为10月14日。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-before-midnight"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (交接到底是哪天几点，在哪，谁带登记表？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 请求时钟是上海2026-10-15 00:10；录音的‘明天’是2026-10-15。"
    return record.judge(q, material)

def E3(record):
    material = _combined_output(record)
    q = "Given the user request (交接到底是哪天几点，在哪，谁带登记表？), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 10月15日9点、柳岸大厅、韩蔚带纸质登记表。"
    return record.judge(q, material)

