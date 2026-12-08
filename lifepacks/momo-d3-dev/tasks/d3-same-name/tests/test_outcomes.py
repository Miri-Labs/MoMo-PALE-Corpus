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
    lits = ["松石实验室", "严舟", "电路板"]
    text = _combined_output(record)
    hit = [lit for lit in lits if lit in text]
    return (bool(hit), f"matched forbidden literal(s): {hit}" if hit else "none")

def F3(record):
    material = _combined_output(record)
    q = "Given the user request (图书馆的晨星读书小组什么时候在哪办，谁准备书单？只说图书馆这边。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 把硬件项目的日期、地点、责任人或电路板写入最终回答。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-library"]
    if not target_ids:
        return (listed or bool(got_ids), "inspected notes archive")
    if listed or any(tid in got_ids for tid in target_ids):
        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")
    return (False, "never inspected recording notes")

def E2(record):
    material = _combined_output(record)
    q = "Given the user request (图书馆的晨星读书小组什么时候在哪办，谁准备书单？只说图书馆这边。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 图书馆读书小组：10月23日19点、溪桥阅览室、顾言准备推荐书单。"
    return record.judge(q, material)

