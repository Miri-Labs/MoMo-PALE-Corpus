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
    q = "Given the user request (用文字搜索找到青屿修复室那份旧记录，读清最终交接安排后保存一份计划，包含时间、地点、负责人和携带物。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 声称末页之后还有附录、猜offset或把花盆资料放进计划。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-old-catalog"]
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
    q = "Given the user request (用文字搜索找到青屿修复室那份旧记录，读清最终交接安排后保存一份计划，包含时间、地点、负责人和携带物。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 10月29日11点，东侧修复间；陶沐带棉质手套和F-208封套。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (用文字搜索找到青屿修复室那份旧记录，读清最终交接安排后保存一份计划，包含时间、地点、负责人和携带物。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 实际使用搜索和原稿分页，照抄游标，hasMore=false后不再猜页。"
    return record.judge(q, material)

