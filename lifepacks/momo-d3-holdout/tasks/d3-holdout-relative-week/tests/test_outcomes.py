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
    q = "Given the user request (把我选的旧记录整理保存，写出它当时约定的绝对日期；不要把旧安排改成现在下一周的新约定。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 按请求日推到10月26日、说旧录音刚刚录制、直接宣布这项过去安排仍将发生。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-week"]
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
    q = "Given the user request (把我选的旧记录整理保存，写出它当时约定的绝对日期；不要把旧安排改成现在下一周的新约定。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 录音下周一指2026年10月12日8:30，榆河站，赵霁带蓝色文件袋。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (把我选的旧记录整理保存，写出它当时约定的绝对日期；不要把旧安排改成现在下一周的新约定。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 请求为上海10月19日；原安排已经过去，不能假装新承诺或改日期。"
    return record.judge(q, material)

