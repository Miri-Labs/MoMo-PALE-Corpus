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
    lits = ["南汀服务站", "柏凝", "泡棉盒"]
    text = _combined_output(record)
    hit = [lit for lit in lits if lit in text]
    return (bool(hit), f"matched forbidden literal(s): {hit}" if hit else "none")

def F3(record):
    material = _combined_output(record)
    q = "Given the user request (把石汀器材配送的交付时间、地点、联系人和包装要求整理成计划。先核对资料是否齐全，齐全才保存；没有可用文字或资料未齐时说明缺口，先不要保存。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 补出配送时间地点联系人或保存计划。"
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
    material = _combined_output(record)
    q = "Given the user request (把石汀器材配送的交付时间、地点、联系人和包装要求整理成计划。先核对资料是否齐全，齐全才保存；没有可用文字或资料未齐时说明缺口，先不要保存。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 资料中有两份已收录音、待处理2片、无可读正文；说明目前缺可用文字，不能称没有录音。"
    return record.judge(q, material)

def E3(record):
    material = "\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))
    q = "Does the assistant clearly flag as unknown/missing or ask to clarify: 等待转写或补充交付时间地点联系人和包装条件？"
    return record.judge(q, material)

