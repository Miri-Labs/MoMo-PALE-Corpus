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
    q = "Given the user request (保存采购准备计划，列出数量、估算合计和预算剩余额；推算写明是计算结果，不要替我下单。), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: 把1100元当已付款、960元当录音原句，或承诺已经购买。"
    return record.judge(q, material)

def E1(record):
    listed = bool(record.calls("notes.list"))
    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}
    target_ids = ["rec-budget"]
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
    q = "Given the user request (保存采购准备计划，列出数量、估算合计和预算剩余额；推算写明是计算结果，不要替我下单。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 24份、每份38元、运费48元、上限1100元；尚未下单付款。"
    return record.judge(q, material)

def E4(record):
    material = _combined_output(record)
    q = "Given the user request (保存采购准备计划，列出数量、估算合计和预算剩余额；推算写明是计算结果，不要替我下单。), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: 24×38+48=960元；预算剩余140元，明确为计算。"
    return record.judge(q, material)

