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
    q = "Given the user request (保存云橡交接计划，把准入、携带物和完成条件都列全并保留来源。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 遗漏验收来源、把材料备齐当交接完成或擅加电动工具。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-access", "rec-materials", "rec-acceptance"]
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
    q = "Given the user request (保存云橡交接计划，把准入、携带物和完成条件都列全并保留来源。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 11月2日9点东门凭工单，程远联络。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (保存云橡交接计划，把准入、携带物和完成条件都列全并保留来源。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 防尘布、两副棉手套；器具现场给，不自带电钻。"
    return record.judge(q, material)

def E5(record):
    material = _combined_output(record)
    q = "Given the user request (保存云橡交接计划，把准入、携带物和完成条件都列全并保留来源。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 梁知和程远共同核对照片并签字才算完成。"
    return record.judge(q, material)

