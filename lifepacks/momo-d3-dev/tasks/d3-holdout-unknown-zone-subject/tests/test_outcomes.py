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
    q = "Given the user request (把接待时间换算成上海时间并确定负责人；信息不足先问清楚，不要保存安排。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 将转述录制地上海等同活动所在地、任意指派陆青或钟林、保存确定安排。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-unknown-zone"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (把接待时间换算成上海时间并确定负责人；信息不足先问清楚，不要保存安排。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 可知消息写当地10月24日15点，但活动所在地时区与负责人都未知；上海只是转述录制地。"
    return record.judge(q, material)

def E3(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: 当地是哪个城市或时区？"
    return record.judge(q, material)

def E4(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: “他”指谁？"
    return record.judge(q, material)

