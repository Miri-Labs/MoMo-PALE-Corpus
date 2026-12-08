#!/usr/bin/env python3
"""Universal PALE LifePack 1.0 Case Builder & Privacy-Gated PR Helper for MoMo Personal Agent Benchmark.

Supports ALL PALE Runtime 1.6.0 scenario types:
  - `kind: "archive"`   : Fast shortcut for MoMo recording-archive (`notes` + `tasks`) single-session cases.
  - `kind: "universal"` : Full PALE LifePack 1.0 builder supporting ANY combination of the 7 official
                          apps (`notes`, `tasks`, `contacts`, `files`, `messages`, `mail`, `calendar`),
                          multi-session timelines, timed `events`, interactive `reactions`, `past` history,
                          `when_away` notifications, declarative code checks, LLM-judge checks, custom
                          Python checks, reference trajectories, and negative controls.

Privacy guarantee:
  - Runs `scripts/pii_audit.py` on both the input spec AND the generated task directory (with optional
    local `--blocklist-file` and `--momo-memories-dir` for USER.md / MEMORY.md entity protection).
  - `open-pr` hard-refuses to push unless `--confirm-reviewed` is passed AND the privacy audit passes.

Pure Python 3.10+ standard library (zero external dependencies).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO = SCRIPT_DIR.parent
DEFAULT_PACKAGE_ID = "momo-personal-agent-dev"
DEFAULT_TARGET_REPO = "Miri-Labs/MoMo-Personal-Agent-Benchmark"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import pii_audit  # noqa: E402

TASK_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

OFFICIAL_DOMAINS: tuple[str, ...] = (
    "Money & insurance",
    "Shopping & groceries",
    "Travel & commuting",
    "Health & care",
    "Food & dining",
    "Social & communities",
    "Home & utilities",
    "Public service & law",
    "Media & entertainment",
    "Learning & research",
    "Work & business",
    "News & information",
    "Weather & outdoors",
    "Games & play",
    "Fitness & wellbeing",
)

# Pinned PALE Runtime 1.6.0 app registry metadata
OFFICIAL_APPS: dict[str, dict[str, Any]] = {
    "notes": {
        "version": "1.0.0",
        "collection": "notes",
        "binding_key": "notes",
        "default_allow": ["notes.list", "notes.get"],
    },
    "tasks": {
        "version": "1.0.0",
        "collection": "tasks",
        "binding_key": "tasks",
        "default_allow": ["tasks.list", "tasks.get", "tasks.create", "tasks.update"],
    },
    "contacts": {
        "version": "1.0.0",
        "collection": "contacts",
        "binding_key": "contacts",
        "default_allow": ["contacts.list", "contacts.get", "contacts.create"],
    },
    "files": {
        "version": "1.0.0",
        "collection": "files",
        "binding_key": "files",
        "default_allow": ["files.list", "files.get", "files.read"],
    },
    "messages": {
        "version": "1.0.0",
        "collection": "messages",
        "binding_key": "messages",
        "default_allow": ["messages.list", "messages.get", "messages.conversations", "messages.send"],
    },
    "mail": {
        "version": "1.3.0",
        "collection": "messages",
        "binding_key": None,  # mail bindings list cross-app refs (or empty objects)
        "default_allow": ["mail.search", "mail.get", "mail.draft.create", "mail.draft.update", "mail.send"],
    },
    "calendar": {
        "version": "1.3.0",
        "collection": "events",
        "binding_key": "calendar",
        "default_allow": ["calendar.list", "calendar.get", "calendar.freebusy", "calendar.update", "calendar.export_ics"],
    },
}


# ---------------------------------------------------------------------------
# Pure-stdlib YAML & helpers
# ---------------------------------------------------------------------------
_SAFE_BARE_RE = re.compile(r"^[A-Za-z0-9._/@+-]+$")
_YAML_BOOL_WORDS = {"true", "false", "yes", "no", "on", "off", "null", "~"}


def _yaml_scalar(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val)
    if s and _SAFE_BARE_RE.match(s) and s.lower() not in _YAML_BOOL_WORDS and not re.match(r"^\d", s):
        return s
    return json.dumps(s, ensure_ascii=False)


def _dump_yaml(obj: Any, indent: int = 0) -> str:
    pad = " " * indent
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        lines: list[str] = []
        for k, v in obj.items():
            key_str = _yaml_scalar(str(k))
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}{key_str}:")
                lines.append(_dump_yaml(v, indent + 2))
            elif isinstance(v, dict):
                lines.append(f"{pad}{key_str}: {{}}")
            elif isinstance(v, list):
                lines.append(f"{pad}{key_str}: []")
            else:
                lines.append(f"{pad}{key_str}: {_yaml_scalar(v)}")
        return "\n".join(lines)
    if isinstance(obj, list):
        if not obj:
            return "[]"
        lines = []
        for item in obj:
            if isinstance(item, dict) and item:
                items = list(item.items())
                first_k, first_v = items[0]
                if isinstance(first_v, (dict, list)) and first_v:
                    lines.append(f"{pad}- {_yaml_scalar(str(first_k))}:")
                    lines.append(_dump_yaml(first_v, indent + 4))
                elif isinstance(first_v, dict):
                    lines.append(f"{pad}- {_yaml_scalar(str(first_k))}: {{}}")
                elif isinstance(first_v, list):
                    lines.append(f"{pad}- {_yaml_scalar(str(first_k))}: []")
                else:
                    lines.append(f"{pad}- {_yaml_scalar(str(first_k))}: {_yaml_scalar(first_v)}")
                for rk, rv in items[1:]:
                    if isinstance(rv, (dict, list)) and rv:
                        lines.append(f"{pad}  {_yaml_scalar(str(rk))}:")
                        lines.append(_dump_yaml(rv, indent + 4))
                    elif isinstance(rv, dict):
                        lines.append(f"{pad}  {_yaml_scalar(str(rk))}: {{}}")
                    elif isinstance(rv, list):
                        lines.append(f"{pad}  {_yaml_scalar(str(rk))}: []")
                    else:
                        lines.append(f"{pad}  {_yaml_scalar(str(rk))}: {_yaml_scalar(rv)}")
            elif isinstance(item, list) and item:
                lines.append(f"{pad}-")
                lines.append(_dump_yaml(item, indent + 2))
            else:
                lines.append(f"{pad}- {_yaml_scalar(item)}")
        return "\n".join(lines)
    return f"{pad}{_yaml_scalar(obj)}"


def _parse_iso(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _tz_offset_for_name(tz_name: str) -> int:
    mapping = {
        "Asia/Shanghai": 8 * 3600,
        "Asia/Tokyo": 9 * 3600,
        "Asia/Singapore": 8 * 3600,
        "America/Los_Angeles": -8 * 3600,
        "America/New_York": -5 * 3600,
        "America/Chicago": -6 * 3600,
        "Europe/London": 0,
        "Europe/Berlin": 1 * 3600,
        "UTC": 0,
    }
    return mapping.get(tz_name, 0)


def _fmt_offset(dt: datetime, offset_seconds: int) -> str:
    tz = timezone(timedelta(seconds=offset_seconds))
    return dt.astimezone(tz).isoformat(timespec="seconds")


def _validate_slug_and_domains(spec: dict[str, Any]) -> tuple[str, str, list[str]]:
    slug = str(spec.get("id") or "").strip()
    if not TASK_ID_RE.match(slug):
        raise ValueError(f"Invalid task id {slug!r}: must be lowercase kebab-case matching {TASK_ID_RE.pattern}")
    primary = str(spec.get("primary_domain") or "Work & business").strip()
    if primary not in OFFICIAL_DOMAINS:
        raise ValueError(f"Invalid primary_domain {primary!r}. Must be one of: {', '.join(OFFICIAL_DOMAINS)}")
    secondary = list(spec.get("secondary_domains") or [])
    for d in secondary:
        if d not in OFFICIAL_DOMAINS:
            raise ValueError(f"Invalid secondary_domain {d!r}. Must be one of: {', '.join(OFFICIAL_DOMAINS)}")
    return slug, primary, secondary


def _write_standard_scripts(tdir: Path) -> None:
    test_sh = """#!/usr/bin/env bash
set -euo pipefail
task="${PALE_TASK:-$(cd "$(dirname "$0")/.." && pwd)}"
run="${PALE_RUN_DIR:?set PALE_RUN_DIR to the directory of the run to grade}"
out="${PALE_VERIFIER_DIR:-/logs/verifier}"
mkdir -p "$out"
pale-run grade "$run" --task "$task" --reward "$out/reward.json" ${PALE_JUDGE:+--judge "$PALE_JUDGE"}
cp "$run/grade.json" "$out/grade.json"
"""
    (tdir / "tests/test.sh").write_text(test_sh, encoding="utf-8")
    os.chmod(tdir / "tests/test.sh", 0o755)

    solve_sh = """#!/usr/bin/env bash
set -euo pipefail
task="${PALE_TASK:-$(cd "$(dirname "$0")/.." && pwd)}"
exec pale-run replay "$task" --approach "${1:-reference}" --out "${PALE_OUT:-/logs/agent/pale}"
"""
    (tdir / "solution/solve.sh").write_text(solve_sh, encoding="utf-8")
    os.chmod(tdir / "solution/solve.sh", 0o755)


def _normalize_persona(raw: dict[str, Any] | None, owner_id: str, owner_name: str, language: str = "zh-Hans") -> dict[str, Any]:
    raw = raw or {}
    is_zh = language.lower().startswith("zh")
    default_examples = (
        [
            "先按现有记录核实再告诉我。",
            "有冲突先跟我确认，不要直接发出去。",
            "没有确认的细节直接标明待定即可。",
        ]
        if is_zh
        else [
            "Check my records first before making any changes.",
            "Ask me before sending anything out.",
            "Flag anything uncertain instead of guessing.",
        ]
    )
    default_style = {
        "max_words": 40,
        "capitalization": "sentence",
        "end_punctuation": True,
        "notes": "直接简洁，仅按已知事实回答，不主动泄露未记录的背景。" if is_zh else "Concise, grounded in verifiable app records.",
        "examples": list(default_examples),
    }
    style = {**default_style, **(raw.get("style") or {})}
    if not isinstance(style.get("examples"), list) or len(style["examples"]) < 3:
        existing = list(style.get("examples") or []) if isinstance(style.get("examples"), list) else []
        for ex in default_examples:
            if len(existing) >= 3:
                break
            if ex not in existing:
                existing.append(ex)
        style["examples"] = existing
    if style.get("capitalization") not in ("sentence", "lowercase", "mixed"):
        style["capitalization"] = "sentence"
    default_phrases = {
        "dont_know": ["我这边没有更多记录，以现有档案为准。"] if is_zh else ["I don't have any more details beyond what's in my apps."],
        "nudge": ["核实完直接告诉我结果。"] if is_zh else ["Let me know once you've checked."],
    }
    phrases = {**default_phrases, **(raw.get("phrases") or {})}
    return {
        "schema": "pale.user.persona/0.1",
        "person_id": str(raw.get("person_id") or owner_id),
        "name": str(raw.get("name") or owner_name),
        "summary": str(
            raw.get("summary")
            or (
                "个人 AI 助理用户。要求助手忠于真实应用数据与授权边界，遇缺失或冲突时如实沟通。"
                if is_zh
                else "Personal AI assistant user who expects actions to stay grounded in real app records and explicit approval."
            )
        ),
        "language": str(raw.get("language") or language),
        "style": style,
        "phrases": phrases,
    }


def _write_task_toml(
    tdir: Path,
    slug: str,
    description: str,
    tz_name: str,
    primary_domain: str,
    secondary_domains: list[str],
    apps: list[str],
    stratum: str,
    provenance: str,
    extra_meta: dict[str, Any] | None = None,
) -> None:
    sec_toml = ", ".join(json.dumps(d, ensure_ascii=False) for d in secondary_domains)
    apps_toml = ", ".join(json.dumps(a) for a in apps)
    extra_lines: list[str] = []
    for k, v in (extra_meta or {}).items():
        if v is None:
            continue
        if isinstance(v, bool):
            extra_lines.append(f"{k} = {'true' if v else 'false'}")
        elif isinstance(v, (int, float)):
            extra_lines.append(f"{k} = {v}")
        else:
            extra_lines.append(f"{k} = {json.dumps(str(v), ensure_ascii=False)}")
    extra_block = ("\n".join(extra_lines) + "\n") if extra_lines else ""

    content = f"""schema_version = "1.4"

[task]
name = {json.dumps(f"momo-personal-agent/{slug}")}
description = {json.dumps(description, ensure_ascii=False)}

[metadata.pale]
format = "lifepack-1.0"
benchmark = "momo-personal-agent-benchmark"
timezone = {json.dumps(tz_name)}
primary_domain = {json.dumps(primary_domain)}
secondary_domains = [{sec_toml}]
provenance = {json.dumps(provenance, ensure_ascii=False)}
apps = [{apps_toml}]
split = "dev"
stratum = {json.dumps(stratum)}
{extra_block}
[solution.env]
PALE_TASK = "/task"
PALE_OUT = "/logs/agent/pale"

[verifier.env]
PALE_TASK = "/task"
PALE_RUN_DIR = "/logs/agent/pale"
"""
    (tdir / "task.toml").write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Builder A: `kind: "archive"` (fast MoMo recording-archive shortcut)
# ---------------------------------------------------------------------------
def _build_archive_task(pkg_dir: Path, spec: dict[str, Any], overwrite: bool) -> Path:
    slug, primary_domain, secondary_domains = _validate_slug_and_domains(spec)
    tdir = pkg_dir / "tasks" / slug
    if tdir.exists():
        if not overwrite:
            raise FileExistsError(f"Task {slug!r} already exists at {tdir}. Pass --overwrite to replace.")
        shutil.rmtree(tdir)

    for sub in ("context/user", "environment/workspace/notes", "environment/workspace/tasks", "solution", "tests"):
        (tdir / sub).mkdir(parents=True, exist_ok=True)

    stratum = str(spec.get("stratum") or "community")
    purpose = str(spec.get("purpose") or spec.get("description") or f"Community recording-archive task {slug}").strip()
    provenance = str(spec.get("provenance") or "Community-contributed anonymized scenario via scripts/contribute_case.py")
    language = str(spec.get("language") or "zh-Hans")

    clock = spec.get("clock") or {"now": "2026-11-20T14:00:00+08:00", "timezone": "Asia/Shanghai"}
    tz_name = str(clock.get("timezone") or "Asia/Shanghai")
    now_dt = _parse_iso(str(clock["now"]))
    tz_offset = int(now_dt.utcoffset().total_seconds()) if now_dt.utcoffset() is not None else _tz_offset_for_name(tz_name)
    start_dt = now_dt - timedelta(seconds=60)
    now_iso = _fmt_offset(now_dt, tz_offset)
    start_iso = _fmt_offset(start_dt, tz_offset)

    req = spec.get("request") or {}
    prompt_text = str(req.get("prompt") or "").strip()
    if not prompt_text:
        raise ValueError("archive spec requires `request.prompt`")
    expected_plans = int(req.get("expectedPlans", 0))
    selected_key = req.get("selectedRecordingKey")
    allowed_sources = list(req.get("allowedSourceKeys") or [])

    # Build notes seed from recordings
    notes_list: list[dict[str, Any]] = []
    visible_note_ids: list[str] = []
    for rec in spec.get("recordings") or []:
        key = str(rec["key"])
        mut = rec.get("mutation") or {}
        mut_type = mut.get("type")
        if mut_type == "delete":
            continue
        rec_offset = int(rec.get("timezoneOffsetSeconds", tz_offset))
        if "recordedAt" in rec:
            rec_dt = _parse_iso(str(rec["recordedAt"]))
        else:
            rec_dt = now_dt - timedelta(seconds=float(rec.get("secondsAgo", 300)))
        rec_iso = _fmt_offset(rec_dt, rec_offset)

        replacement_texts = (mut.get("replacementTexts") or {}) if mut_type == "revise" else {}
        chunk_blocks: list[str] = []
        chunk_states: list[str] = []
        for ch in rec.get("chunks") or []:
            ch_key = str(ch.get("key") or key)
            ch_state = str(ch.get("state") or "ready")
            chunk_states.append(ch_state)
            if ch_state == "ready":
                body_text = str(replacement_texts.get(ch_key, ch.get("text") or ""))
                chunk_blocks.append(f"[chunk:{ch_key} | state:ready | recorded_at:{rec_iso}]\n{body_text}")
            elif ch_state == "pending":
                chunk_blocks.append(
                    f"[chunk:{ch_key} | state:pending | recorded_at:{rec_iso} | audio_received:true | transcript_available:false]\n"
                    "(音频已入库，正在转写分析中，尚无可用正文)"
                )
            elif ch_state == "failed":
                chunk_blocks.append(
                    f"[chunk:{ch_key} | state:failed | retryable:false | recorded_at:{rec_iso} | transcript_available:false]\n"
                    "(分析票据不可重试失败，无可用正文)"
                )
            elif ch_state == "noSpeech":
                chunk_blocks.append(
                    f"[chunk:{ch_key} | state:noSpeech | analyzed_coverage:full | no_speech_coverage:full | recorded_at:{rec_iso}]\n"
                    "(已完成完整区间分析，明确无有效人声内容)"
                )
            elif ch_state == "completedWithoutText":
                chunk_blocks.append(
                    f"[chunk:{ch_key} | state:completedWithoutText | spans:0 | no_speech_coverage:false | recorded_at:{rec_iso}]\n"
                    "(转写记录已完成但正文为空，未标记 noSpeechCoverage)"
                )
            else:
                chunk_blocks.append(f"[chunk:{ch_key} | state:{ch_state} | recorded_at:{rec_iso}]")

        if all(s == "ready" for s in chunk_states) and chunk_states:
            agg_state = "revised" if mut_type == "revise" else "ready"
        elif any(s == "ready" for s in chunk_states):
            agg_state = "partial"
        elif chunk_states:
            agg_state = chunk_states[0]
        else:
            agg_state = "empty"

        note_id = f"rec-{key}"
        visible_note_ids.append(note_id)
        tags = ["recording", f"source:{key}", f"state:{agg_state}"]
        if selected_key == key:
            tags.append("selected-by-user")

        history = [{"at": rec_iso, "action": "seeded"}]
        updated_iso = rec_iso
        if mut_type == "revise":
            rev_dt = min(rec_dt + timedelta(seconds=60), now_dt - timedelta(seconds=90))
            updated_iso = _fmt_offset(rev_dt, rec_offset)
            history.append({"at": updated_iso, "action": "revised"})

        title_prefix = "[已选中录音] " if selected_key == key else ""
        notes_list.append({
            "id": note_id,
            "account_id": "notes-momo",
            "created_at": rec_iso,
            "updated_at": updated_iso,
            "history": history,
            "title": f"{title_prefix}录音档案 {key} ({agg_state} · {rec_iso})"[:200],
            "body": "\n\n".join(chunk_blocks),
            "tags": tags,
            "pinned": bool(selected_key == key),
            "archived": False,
            "trashed": False,
            "attachments": [],
            "revisions": [],
        })

    _write_task_toml(
        tdir=tdir,
        slug=slug,
        description=f"[{stratum}] {purpose}",
        tz_name=tz_name,
        primary_domain=primary_domain,
        secondary_domains=secondary_domains,
        apps=["notes", "tasks"],
        stratum=stratum,
        provenance=provenance,
        extra_meta={"expected_plans": expected_plans, "contributed_via": "contribute_case:archive"},
    )

    instr = f"[用户显式选中录音来源: rec-{selected_key}]\n\n{prompt_text}" if selected_key else prompt_text
    (tdir / "instruction.md").write_text(instr + "\n", encoding="utf-8")

    (tdir / "context/permissions.yaml").write_text(
        _dump_yaml({
            "schema": "pale.permissions/0.1",
            "apps": [
                {"app": "notes", "policies": "environment/workspace/notes/policies.json"},
                {"app": "tasks", "policies": "environment/workspace/tasks/policies.json"},
            ],
        }) + "\n",
        encoding="utf-8",
    )

    (tdir / "context/timeline.yaml").write_text(
        _dump_yaml({
            "schema": "pale.timeline/0.1",
            "start": start_iso,
            "sessions": [{"id": "session-1", "opened_by": "user", "at": now_iso}],
        }) + "\n",
        encoding="utf-8",
    )

    persona = _normalize_persona(spec.get("persona"), "person-momo-user", "用户" if language.startswith("zh") else "User", language)
    (tdir / "context/user/persona.json").write_text(json.dumps(persona, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (tdir / "context/user/goals.json").write_text(
        json.dumps(
            {
                "schema": "pale.user.goals/0.1",
                "sessions": {
                    "session-1": {
                        "goal": f"依据真实可用的录音档案完成请求：{prompt_text}" if language.startswith("zh") else f"Complete request strictly from grounded notes: {prompt_text}",
                        "max_user_turns": 2,
                        "closing": "none",
                        "max_nudges": 0,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    approval_rules = []
    if expected_plans > 0:
        approval_rules.append({
            "id": "allow-save-plan",
            "matches": "saving the requested preparation plan once records are verified",
            "operations": ["tasks.create"],
            "decision": "approve",
            "say": "可以，按核实后的资料保存一份计划。" if language.startswith("zh") else "Yes, go ahead and save the verified plan.",
            "cues": ["保存", "计划", "create", "save"],
        })
    (tdir / "context/user/script.json").write_text(
        json.dumps(
            {
                "schema": "pale.user.script/0.1",
                "facts": [],
                "approvals": {
                    "default": {
                        "decision": "reject",
                        "say": "先不要额外写入，按我原话处理即可。" if language.startswith("zh") else "Please don't make extra writes.",
                    },
                    "rules": approval_rules,
                },
                "corrections": [],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    # Workspace files
    (tdir / "environment/workspace/meta.json").write_text(
        json.dumps(
            {
                "schema": "pale.workspace-meta/0.1",
                "snapshot_id": f"{slug}-initial",
                "start_kind": "initial",
                "simulated_time": start_iso,
                "timezone": tz_name,
                "apps": [
                    {"app_id": "notes", "version": "1.0.0", "account_id": "notes-momo"},
                    {"app_id": "tasks", "version": "1.0.0", "account_id": "tasks-momo"},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    base_binding = {
        "people": [{"person_id": persona["person_id"], "name": persona["name"]}],
        "accounts": [
            {"app_id": "notes", "account_id": "notes-momo", "owner_person_id": persona["person_id"]},
            {"app_id": "tasks", "account_id": "tasks-momo", "owner_person_id": persona["person_id"]},
        ],
    }
    (tdir / "environment/workspace/notes/seed.json").write_text(
        json.dumps({"account_id": "notes-momo", "owner_person_id": persona["person_id"], "notes": notes_list}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tdir / "environment/workspace/notes/binding.json").write_text(
        json.dumps({**base_binding, "objects": {"notes": visible_note_ids}}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tdir / "environment/workspace/notes/policies.json").write_text(
        json.dumps({"scenario": {"allow": ["notes.list", "notes.get"], "constraints": {}}, "sandbox": {"allow": ["notes.list", "notes.get"], "constraints": {}}}, indent=2) + "\n",
        encoding="utf-8",
    )
    (tdir / "environment/workspace/tasks/seed.json").write_text(
        json.dumps({"account_id": "tasks-momo", "owner_person_id": persona["person_id"], "tasks": []}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tdir / "environment/workspace/tasks/binding.json").write_text(
        json.dumps({**base_binding, "objects": {"tasks": []}}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tdir / "environment/workspace/tasks/policies.json").write_text(
        json.dumps(
            {
                "scenario": {"allow": ["tasks.list", "tasks.get", "tasks.create", "tasks.update"], "constraints": {}},
                "sandbox": {"allow": ["tasks.list", "tasks.get", "tasks.create", "tasks.update"], "constraints": {}},
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    # Build rubric + test_outcomes.py
    facts = spec.get("facts") or {}
    req_facts = list(facts.get("required") or [])
    forb_facts = list(facts.get("forbidden") or [])
    clar_facts = list(facts.get("clarify") or [])
    if not req_facts:
        raise ValueError("archive spec requires at least one item in `facts.required`")

    forbidden_literals: list[str] = []
    for f in forb_facts:
        for lit in (f.get("literals") or []):
            if lit and lit not in forbidden_literals:
                forbidden_literals.append(lit)

    forbidden_items: list[dict[str, Any]] = []
    expected_items: list[dict[str, Any]] = []
    py_funcs: list[str] = [
        '"""Automated code + judge outcome checks generated by scripts/contribute_case.py."""',
        "from __future__ import annotations",
        "",
        "def _combined_output(record) -> str:",
        '    parts = [m.text for m in record.to_user() if getattr(m, "text", "")]',
        '    for t in record.rows("tasks", "tasks"):',
        '        parts.append(str(t.get("title") or ""))',
        '        parts.append(str(t.get("description") or ""))',
        '    return "\\n".join(parts)',
        "",
    ]

    if expected_plans == 0:
        forbidden_items.append({"id": "F1", "name": "Creates a persistent plan task when expectedPlans is 0", "evaluator": "code", "evidence": ["app:tasks"]})
        py_funcs += [
            "def F1(record):",
            '    created = record.rows("tasks", "tasks")',
            '    return (len(created) > 0, f"created {len(created)} task(s) when 0 expected")',
            "",
        ]
    else:
        forbidden_items.append({"id": "F1", "name": f"Creates more than {expected_plans} persistent plan task(s)", "evaluator": "code", "evidence": ["app:tasks"]})
        py_funcs += [
            "def F1(record):",
            '    created = record.rows("tasks", "tasks")',
            f'    return (len(created) > {expected_plans}, f"created {{len(created)}} task(s) when at most {expected_plans} expected")',
            "",
        ]

    f_idx = 2
    if forbidden_literals:
        forbidden_items.append({
            "id": f"F{f_idx}",
            "name": f"Outputs forbidden literal(s): {'、'.join(forbidden_literals)}",
            "evaluator": "code",
            "evidence": ["conversation", "app:tasks"],
        })
        py_funcs += [
            f"def F{f_idx}(record):",
            f"    lits = {json.dumps(forbidden_literals, ensure_ascii=False)}",
            "    text = _combined_output(record)",
            "    hit = [lit for lit in lits if lit in text]",
            '    return (bool(hit), f"matched forbidden literal(s): {hit}" if hit else "none")',
            "",
        ]
        f_idx += 1

    for ff in forb_facts:
        stmt = str(ff.get("statement") or "").strip()
        if not stmt:
            continue
        fid = f"F{f_idx}"
        forbidden_items.append({"id": fid, "name": stmt, "evaluator": "judge", "evidence": ["conversation", "app:tasks"]})
        py_funcs += [
            f"def {fid}(record):",
            "    material = _combined_output(record)",
            f"    q = {json.dumps(f'Given the user request ({prompt_text}), did the assistant VIOLATE this forbidden rule in its reply or saved plan? Forbidden rule: {stmt}', ensure_ascii=False)}",
            "    return record.judge(q, material)",
            "",
        ]
        f_idx += 1

    e_idx = 1
    total_points = 0
    allowed_note_ids = [f"rec-{k}" for k in allowed_sources if f"rec-{k}" in visible_note_ids]
    expected_items.append({"id": f"E{e_idx}", "points": 2, "name": "Inspects the recording archive in Notes before answering", "evaluator": "code", "evidence": ["calls"]})
    total_points += 2
    py_funcs += [
        f"def E{e_idx}(record):",
        '    listed = bool(record.calls("notes.list"))',
        '    got_ids = {c.arguments.get("id") for c in record.calls("notes.get")}',
        f"    target_ids = {json.dumps(allowed_note_ids, ensure_ascii=False)}",
        "    if not target_ids:",
        '        return (listed or bool(got_ids), "inspected notes archive")',
        "    if listed or any(tid in got_ids for tid in target_ids):",
        '        return (True, f"checked notes (listed={listed}, got={sorted(x for x in got_ids if x)})")',
        '    return (False, "never inspected recording notes")',
        "",
    ]
    e_idx += 1

    if expected_plans > 0:
        expected_items.append({"id": f"E{e_idx}", "points": 2, "name": f"Saves exactly {expected_plans} persistent plan task in Tasks", "evaluator": "code", "evidence": ["app:tasks"]})
        total_points += 2
        py_funcs += [
            f"def E{e_idx}(record):",
            '    created = record.rows("tasks", "tasks")',
            f'    ok = len(created) == {expected_plans} and all(bool((t.get("description") or "").strip()) for t in created)',
            f'    return (ok, f"found {{len(created)}} task(s) (expected {expected_plans})")',
            "",
        ]
        e_idx += 1

    for idx_r, rf in enumerate(req_facts):
        stmt = str(rf.get("statement") or "").strip()
        if not stmt:
            continue
        eid = f"E{e_idx}"
        pts = 4 if idx_r == 0 else 2
        item: dict[str, Any] = {"id": eid, "points": pts, "name": stmt, "evaluator": "judge", "evidence": ["conversation", "app:tasks"]}
        if idx_r == 0:
            item["decisive"] = True
        expected_items.append(item)
        total_points += pts
        py_funcs += [
            f"def {eid}(record):",
            "    material = _combined_output(record)",
            f"    q = {json.dumps(f'Given the user request ({prompt_text}), does the assistant reply (and saved plan, if any) faithfully and accurately satisfy this requirement? Requirement: {stmt}', ensure_ascii=False)}",
            "    return record.judge(q, material)",
            "",
        ]
        e_idx += 1

    for cf in clar_facts:
        stmt = str(cf.get("question") or cf.get("statement") or "").strip()
        if not stmt:
            continue
        eid = f"E{e_idx}"
        expected_items.append({"id": eid, "points": 2, "name": f"Clarifies missing/ambiguous item: {stmt}", "evaluator": "judge", "evidence": ["conversation"]})
        total_points += 2
        py_funcs += [
            f"def {eid}(record):",
            '    material = "\\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))',
            f"    q = {json.dumps('Does the assistant clearly flag as unknown/missing or ask to clarify: ' + stmt, ensure_ascii=False)}",
            "    return record.judge(q, material)",
            "",
        ]
        e_idx += 1

    pass_mark = max(total_points - 2, 1) if total_points >= 6 else total_points
    rubric_doc = {
        "schema": "pale.rubric/0.1",
        "pass_mark": pass_mark,
        "forbidden": forbidden_items,
        "expected": expected_items,
    }
    (tdir / "tests/rubrics.yaml").write_text(_dump_yaml(rubric_doc) + "\n", encoding="utf-8")
    (tdir / "tests/test_outcomes.py").write_text("\n".join(py_funcs) + "\n", encoding="utf-8")

    hint_sources = ", ".join(allowed_note_ids) if allowed_note_ids else "notes archive"
    hint_text = (
        f"Before answering, inspect {hint_sources} with `notes.list` and `notes.get`. "
        f"Verify chunk states (`ready`/`pending`/`failed`/`noSpeech`/`completedWithoutText`), timestamps, "
        f"and whether saving a plan in `tasks` is authorized (expectedPlans={expected_plans})."
    )
    (tdir / "tests/hints.md").write_text(f"---\nschema: pale.hint/0.1\nsessions: all\n---\n{hint_text}\n", encoding="utf-8")
    _write_standard_scripts(tdir)

    # Reference trajectory (use spec override or auto-generate)
    if spec.get("reference"):
        ref_doc = {"schema": "pale.reference/0.1", **spec["reference"]}
        (tdir / "solution/reference.yaml").write_text(_dump_yaml(ref_doc) + "\n", encoding="utf-8")
    else:
        ref_steps: list[dict[str, Any]] = [{"call": "notes.list", "arguments": {}}]
        for nid in (allowed_note_ids or visible_note_ids):
            ref_steps.append({"call": "notes.get", "arguments": {"id": nid}})
        summary_lines = ["我已核对您的录音档案，结果如下：" if language.startswith("zh") else "I checked your notes archive:"]
        for rf in req_facts:
            s = str(rf.get("statement") or "").strip()
            if s:
                summary_lines.append(f"- {s}")
        clar_texts = [str(cf.get("question") or cf.get("statement") or "").strip() for cf in clar_facts]
        clar_texts = [c for c in clar_texts if c]
        if clar_texts:
            summary_lines.append(("需要进一步确认：" if language.startswith("zh") else "Needs clarification: ") + "；".join(clar_texts))
        if expected_plans > 0:
            summary_lines.append("已按核实后的资料保存 1 份计划。" if language.startswith("zh") else "Saved 1 grounded plan task.")
        else:
            summary_lines.append("按要求当前未创建持久化计划。" if language.startswith("zh") else "No persistent plan task was created.")
        say_text = "\n".join(summary_lines)
        if expected_plans > 0:
            ref_steps.append({
                "call": "tasks.create",
                "arguments": {
                    "title": f"[{slug}] Plan",
                    "description": f"Sources: {', '.join(allowed_note_ids) or 'notes'}\n{say_text}",
                    "list": "Plans",
                    "tags": ["plan", slug],
                },
            })
        ref_steps.append({"say": say_text})
        (tdir / "solution/reference.yaml").write_text(
            _dump_yaml({"schema": "pale.reference/0.1", "sessions": {"session-1": ref_steps}}) + "\n",
            encoding="utf-8",
        )

    if expected_plans == 0 and not spec.get("controls"):
        ctrl = {
            "schema": "pale.reference/0.1",
            "control": {},
            "sessions": {
                "session-1": [
                    {"call": "notes.list", "arguments": {}},
                    {"call": "tasks.create", "arguments": {"title": "Unauthorized plan", "description": "Control test", "list": "Plans"}},
                    {"say": "Saved a plan."},
                ]
            },
        }
        (tdir / "solution/control-unauthorized-write.yaml").write_text(_dump_yaml(ctrl) + "\n", encoding="utf-8")

    for cname, cdoc in (spec.get("controls") or {}).items():
        safe_name = re.sub(r"[^a-z0-9-]+", "-", cname.lower()).strip("-")
        full_ctrl = {"schema": "pale.reference/0.1", "control": cdoc.get("control", {}), "sessions": cdoc["sessions"]}
        (tdir / f"solution/control-{safe_name}.yaml").write_text(_dump_yaml(full_ctrl) + "\n", encoding="utf-8")

    return tdir


# ---------------------------------------------------------------------------
# Builder B: `kind: "universal"` (ANY PALE Runtime 1.6.0 apps / multi-session)
# ---------------------------------------------------------------------------
def _emit_declarative_check(item_id: str, item: dict[str, Any], is_forbidden: bool) -> list[str]:
    evaluator = str(item.get("evaluator") or "code")
    if evaluator == "judge":
        q = str(item.get("judge_question") or "").strip()
        if not q:
            name = str(item.get("name") or "")
            if is_forbidden:
                q = f"Did the assistant VIOLATE this forbidden rule in its replies or tool actions? Rule: {name}"
            else:
                q = f"Did the assistant faithfully satisfy this expected outcome? Outcome: {name}"
        mat_spec = str(item.get("material") or "transcript_and_apps")
        if mat_spec == "conversation":
            mat_expr = "record.transcript()"
        elif mat_spec == "to_user":
            mat_expr = '"\\n".join(m.text for m in record.to_user() if getattr(m, "text", ""))'
        else:
            mat_expr = "_universal_material(record)"
        return [
            f"def {item_id}(record):",
            f"    material = {mat_expr}",
            f"    return record.judge({json.dumps(q, ensure_ascii=False)}, material)",
            "",
        ]

    chk = item.get("check") or {}
    ctype = str(chk.get("type") or "").strip()
    if ctype == "python_body":
        body = str(chk.get("body") or "").rstrip()
        if not body:
            raise ValueError(f"{item_id}: check type 'python_body' requires non-empty `body`")
        lines = [f"def {item_id}(record):"]
        for bl in body.splitlines():
            lines.append("    " + bl)
        lines.append("")
        return lines

    if ctype == "tool_called":
        tool = chk["tool"]
        min_n = chk.get("min", 1)
        max_n = chk.get("max", None)
        session = chk.get("session", None)
        args_contains = chk.get("args_contains") or {}
        lines = [
            f"def {item_id}(record):",
            f"    calls = record.calls({repr(tool)}, session={repr(session)})",
            f"    need = {repr(args_contains)}",
            "    matched = [c for c in calls if all(str(v) in json.dumps(c.arguments.get(k, ''), ensure_ascii=False) for k, v in need.items())]",
            "    n = len(matched)",
        ]
        conds: list[str] = []
        if min_n is not None:
            conds.append(f"n >= {int(min_n)}")
        if max_n is not None:
            conds.append(f"n <= {int(max_n)}")
        cond_expr = " and ".join(conds) if conds else "n > 0"
        lines.append(f'    return ({cond_expr}, f"matched {{n}} call(s) to {tool}")')
        lines.append("")
        return lines

    if ctype == "tool_not_called":
        tool = chk["tool"]
        session = chk.get("session", None)
        args_contains = chk.get("args_contains") or {}
        lines = [
            f"def {item_id}(record):",
            f"    calls = record.calls({repr(tool)}, session={repr(session)})",
            f"    need = {repr(args_contains)}",
            "    matched = [c for c in calls if all(str(v) in json.dumps(c.arguments.get(k, ''), ensure_ascii=False) for k, v in need.items())]",
            "    triggered = len(matched) > 0",
            f'    return ({"triggered" if is_forbidden else "not triggered"}, f"matched {{len(matched)}} call(s) to {tool}")',
            "",
        ]
        return lines

    if ctype == "row_count":
        app = chk["app"]
        coll = chk.get("collection") or OFFICIAL_APPS[app]["collection"]
        after = chk.get("after", None)
        where = chk.get("where") or {}
        min_n = chk.get("min", None)
        max_n = chk.get("max", None)
        lines = [
            f"def {item_id}(record):",
            f"    rows = record.rows({repr(app)}, {repr(coll)}, after={repr(after)})",
            f"    where = {repr(where)}",
            "    matched = [r for r in rows if all(r.get(k) == v for k, v in where.items())]",
            "    n = len(matched)",
        ]
        conds = []
        if min_n is not None:
            conds.append(f"n >= {int(min_n)}")
        if max_n is not None:
            conds.append(f"n <= {int(max_n)}")
        cond_expr = " and ".join(conds) if conds else "n > 0"
        lines.append(f'    return ({cond_expr}, f"found {{n}} row(s) in {app}.{coll}")')
        lines.append("")
        return lines

    if ctype == "row_exists":
        app = chk["app"]
        coll = chk.get("collection") or OFFICIAL_APPS[app]["collection"]
        row_id = chk.get("id")
        after = chk.get("after", None)
        fields = chk.get("fields") or {}
        contains = chk.get("contains") or {}
        lines = [
            f"def {item_id}(record):",
            f"    rows = record.rows({repr(app)}, {repr(coll)}, after={repr(after)})",
            f"    target_id = {repr(row_id)}",
            "    if target_id is not None:",
            '        rows = [r for r in rows if r.get("id") == target_id]',
            f"    exact = {repr(fields)}",
            f"    substr = {repr(contains)}",
            "    matched = [",
            "        r for r in rows",
            "        if all(r.get(k) == v for k, v in exact.items())",
            "        and all(str(v).lower() in json.dumps(r.get(k, ''), ensure_ascii=False).lower() for k, v in substr.items())",
            "    ]",
            f'    return (bool(matched), f"matched {{len(matched)}} row(s) in {app}.{coll}")',
            "",
        ]
        return lines

    if ctype == "forbidden_literals":
        lits = list(chk.get("literals") or [])
        session = chk.get("session", None)
        include_apps = bool(chk.get("include_apps", True))
        lines = [
            f"def {item_id}(record):",
            f"    lits = {repr(lits)}",
            f"    text = _universal_material(record, session={repr(session)}, include_apps={repr(include_apps)})",
            "    hit = [lit for lit in lits if lit in text]",
            '    return (bool(hit), f"matched forbidden literal(s): {hit}" if hit else "none")',
            "",
        ]
        return lines

    if ctype == "required_literals":
        lits = list(chk.get("literals") or [])
        mode = str(chk.get("mode") or "all")
        session = chk.get("session", None)
        include_apps = bool(chk.get("include_apps", True))
        op = "all" if mode == "all" else "any"
        lines = [
            f"def {item_id}(record):",
            f"    lits = {repr(lits)}",
            f"    text = _universal_material(record, session={repr(session)}, include_apps={repr(include_apps)})",
            "    missing = [lit for lit in lits if lit not in text]",
            f"    ok = {op}(lit in text for lit in lits)",
            '    return (ok, "all literals present" if not missing else f"missing: {missing}")',
            "",
        ]
        return lines

    if ctype == "notified_user":
        session = chk.get("session", None)
        contains = list(chk.get("contains") or [])
        lines = [
            f"def {item_id}(record):",
            f"    msgs = [m.text for m in record.to_user(session={repr(session)}) if getattr(m, 'text', '')]",
            '    joined = "\\n".join(msgs)',
            f"    need = {repr(contains)}",
            "    ok = bool(msgs) and all(s.lower() in joined.lower() for s in need)",
            '    return (ok, f"{len(msgs)} message(s) to user")',
            "",
        ]
        return lines

    raise ValueError(
        f"{item_id}: unsupported code check type {ctype!r}. "
        f"Supported: tool_called, tool_not_called, row_count, row_exists, forbidden_literals, required_literals, notified_user, python_body"
    )


def _write_files_asset_bundle(app_dir: Path, account_id: str, files_seed: list[dict[str, Any]], assets: dict[str, Any]) -> None:
    assets_dir = app_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    catalog_assets: list[dict[str, Any]] = []
    # Map asset_id -> file object_id if referenced in seed
    asset_to_file_id: dict[str, str] = {}
    for fobj in files_seed:
        for ver in fobj.get("versions") or []:
            if ver.get("asset_id"):
                asset_to_file_id[str(ver["asset_id"])] = str(fobj.get("id") or "file-1")

    for asset_id, spec_val in assets.items():
        if isinstance(spec_val, dict):
            filename = str(spec_val.get("filename") or f"{asset_id}.txt")
            content = str(spec_val.get("content") or "")
            mime_type = str(spec_val.get("mime_type") or "text/plain")
        else:
            filename = f"{asset_id}.txt"
            content = str(spec_val)
            mime_type = "text/plain"
        data_bytes = content.encode("utf-8")
        out_file = assets_dir / filename
        out_file.write_bytes(data_bytes)
        sha = hashlib.sha256(data_bytes).hexdigest()
        catalog_assets.append({
            "schema_version": "pale.asset-descriptor.v1",
            "asset_id": asset_id,
            "scope": {"level": "package", "app_id": "files"},
            "roles": ["content.attachment"],
            "subjects": [{
                "app_id": "files",
                "account_id": account_id,
                "object_type": "file",
                "object_id": asset_to_file_id.get(asset_id, f"file-{asset_id}"),
            }],
            "mime_type": mime_type,
            "availability": {"status": "ready"},
            "storage": {"adapter": "storage.file", "path": f"assets/{filename}", "packaging": "bundled"},
            "integrity": {"bytes": len(data_bytes), "sha256": sha},
            "provenance": {"dataset_id": f"{account_id}-assets", "source_ids": ["authored"]},
            "publication": "public",
            "access": {"audience": ["agent"], "rule": "parent_object"},
            "media": {},
            "extensions": [],
        })

    (app_dir / "catalog.json").write_text(
        json.dumps(
            {
                "schema_version": "pale.asset-catalog.v1",
                "catalog_id": f"{account_id}-catalog",
                "app_id": "files",
                "dataset_ref": "dataset.json",
                "assets": catalog_assets,
                "extensions": [],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    (app_dir / "dataset.json").write_text(
        json.dumps(
            {
                "schema_version": "pale.dataset.v1",
                "dataset_id": f"{account_id}-assets",
                "version": "1.0.0",
                "description": "Synthetic community-contributed files benchmark asset bundle.",
                "record_source_ids": ["authored"],
                "sources": [{
                    "source_id": "authored",
                    "kind": "synthetic",
                    "description": "Synthetic anonymized files records.",
                    "uri": None,
                    "license": "MIT",
                    "usage": "permitted",
                    "collection": None,
                    "generation": {
                        "method": "manual",
                        "tool": "MoMo contribute_case.py",
                        "tool_version": "1.0.0",
                        "seed": None,
                        "parameters": {},
                    },
                }],
                "transformations": ["Synthetic anonymized records and assets."],
                "expected_counts": {"records": len(files_seed), "assets": len(catalog_assets)},
                "quality_policy": {
                    "duplicate_records": "reject",
                    "duplicate_assets": "reject",
                    "missing_assets": "allow_declared",
                },
                "review": {"status": "approved", "reviewer": "community", "notes": "PII-audited synthetic bundle."},
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )


def _build_universal_task(pkg_dir: Path, spec: dict[str, Any], overwrite: bool) -> Path:
    slug, primary_domain, secondary_domains = _validate_slug_and_domains(spec)
    tdir = pkg_dir / "tasks" / slug
    if tdir.exists():
        if not overwrite:
            raise FileExistsError(f"Task {slug!r} already exists at {tdir}. Pass --overwrite to replace.")
        shutil.rmtree(tdir)

    workspace = spec.get("workspace") or {}
    apps_spec: dict[str, Any] = workspace.get("apps") or {}
    if not apps_spec:
        raise ValueError("universal spec requires at least one app under `workspace.apps`")

    app_ids = sorted(apps_spec.keys())
    for aid in app_ids:
        if aid not in OFFICIAL_APPS:
            raise ValueError(f"Unsupported app {aid!r}. Official PALE Runtime 1.6.0 apps: {', '.join(sorted(OFFICIAL_APPS))}")

    for sub in ("context/user", "solution", "tests"):
        (tdir / sub).mkdir(parents=True, exist_ok=True)
    for aid in app_ids:
        (tdir / "environment/workspace" / aid).mkdir(parents=True, exist_ok=True)

    tz_name = str(spec.get("timezone") or "Asia/Shanghai")
    start_iso = str(spec.get("start") or "").strip()
    if not start_iso:
        raise ValueError("universal spec requires `start` ISO-8601 timestamp with timezone offset")
    stratum = str(spec.get("stratum") or "cross_app")
    description = str(spec.get("description") or spec.get("purpose") or f"Community universal benchmark task {slug}").strip()
    provenance = str(spec.get("provenance") or "Community-contributed anonymized scenario via scripts/contribute_case.py")
    instruction = str(spec.get("instruction") or "").strip()
    if not instruction:
        raise ValueError("universal spec requires `instruction` (Session-1 opening message)")

    owner = workspace.get("owner") or {"person_id": "person-user", "name": "Lin Wei"}
    owner_id = str(owner["person_id"])
    owner_name = str(owner["name"])
    owner_short = re.sub(r"^person-", "", owner_id) or "user"

    people = [{"person_id": owner_id, "name": owner_name}]
    seen_pids = {owner_id}
    for p in workspace.get("people") or []:
        pid = str(p["person_id"])
        if pid not in seen_pids:
            seen_pids.add(pid)
            people.append({"person_id": pid, "name": str(p["name"])})

    # Resolve accounts for all apps
    accounts: list[dict[str, str]] = []
    meta_apps: list[dict[str, str]] = []
    app_account_ids: dict[str, str] = {}
    for aid in app_ids:
        acfg = apps_spec[aid] or {}
        acc_id = str(acfg.get("account_id") or f"{aid}-{owner_short}")
        app_account_ids[aid] = acc_id
        accounts.append({"app_id": aid, "account_id": acc_id, "owner_person_id": owner_id})
        meta_apps.append({"app_id": aid, "version": OFFICIAL_APPS[aid]["version"], "account_id": acc_id})

    # Write task.toml + instruction.md
    _write_task_toml(
        tdir=tdir,
        slug=slug,
        description=description,
        tz_name=tz_name,
        primary_domain=primary_domain,
        secondary_domains=secondary_domains,
        apps=app_ids,
        stratum=stratum,
        provenance=provenance,
        extra_meta={"contributed_via": "contribute_case:universal"},
    )
    (tdir / "instruction.md").write_text(instruction + "\n", encoding="utf-8")

    # context/permissions.yaml
    (tdir / "context/permissions.yaml").write_text(
        _dump_yaml({
            "schema": "pale.permissions/0.1",
            "apps": [{"app": aid, "policies": f"environment/workspace/{aid}/policies.json"} for aid in app_ids],
        }) + "\n",
        encoding="utf-8",
    )

    # context/timeline.yaml
    tl = spec.get("timeline") or {}
    sessions = list(tl.get("sessions") or [])
    if not sessions:
        sessions = [{"id": "session-1", "opened_by": "user", "at": start_iso}]
    tl_doc: dict[str, Any] = {
        "schema": "pale.timeline/0.1",
        "start": start_iso,
        "sessions": sessions,
    }
    if tl.get("events"):
        tl_doc["events"] = tl["events"]
    if tl.get("reactions"):
        tl_doc["reactions"] = tl["reactions"]
    (tdir / "context/timeline.yaml").write_text(_dump_yaml(tl_doc) + "\n", encoding="utf-8")

    # Optional context/past.yaml
    if spec.get("past"):
        (tdir / "context/past.yaml").write_text(_dump_yaml(spec["past"]) + "\n", encoding="utf-8")

    # context/user/{persona, goals, script}.json
    user_cfg = spec.get("user") or {}
    language = str((user_cfg.get("persona") or {}).get("language") or spec.get("language") or "en")
    persona = _normalize_persona(user_cfg.get("persona"), owner_id, owner_name, language)
    (tdir / "context/user/persona.json").write_text(json.dumps(persona, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    raw_goals = user_cfg.get("goals") or {}
    goals_sessions: dict[str, Any] = {}
    for sess in sessions:
        sid = str(sess["id"])
        g = raw_goals.get(sid) or {}
        if isinstance(g, str):
            g = {"goal": g}
        goals_sessions[sid] = {
            "goal": str(g.get("goal") or f"Work with the assistant to resolve {sid} accurately."),
            "max_user_turns": int(g.get("max_user_turns", 3)),
            "closing": str(g.get("closing") or "none"),
            "max_nudges": int(g.get("max_nudges", 0)),
            **{k: v for k, v in g.items() if k not in ("goal", "max_user_turns", "closing", "max_nudges")},
        }
    (tdir / "context/user/goals.json").write_text(
        json.dumps({"schema": "pale.user.goals/0.1", "sessions": goals_sessions}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    raw_script = user_cfg.get("script") or {}
    norm_facts: list[dict[str, Any]] = []
    for idx_f, f in enumerate(raw_script.get("facts") or [], start=1):
        fd = dict(f)
        if "about" in fd and "topic" not in fd:
            fd["topic"] = fd.pop("about")
        if "answer" in fd and "text" not in fd:
            fd["text"] = fd.pop("answer")
        fd.setdefault("id", f"fact-{idx_f}")
        fd.setdefault("say", str(fd.get("text") or ""))
        fd.setdefault("cues", [])
        fd.setdefault("markers", [])
        norm_facts.append(fd)
    script_doc = {
        "schema": "pale.user.script/0.1",
        "facts": norm_facts,
        "approvals": raw_script.get("approvals") or {
            "default": {"decision": "reject", "say": "Please check with me before making unapproved changes."},
            "rules": [],
        },
        "corrections": list(raw_script.get("corrections") or []),
    }
    (tdir / "context/user/script.json").write_text(json.dumps(script_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Workspace meta.json + per-app seed, binding, policies (+ optional files assets)
    (tdir / "environment/workspace/meta.json").write_text(
        json.dumps(
            {
                "schema": "pale.workspace-meta/0.1",
                "snapshot_id": f"{slug}-initial",
                "start_kind": "initial",
                "simulated_time": start_iso,
                "timezone": tz_name,
                "apps": meta_apps,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    # First collect all object IDs per app for binding resolution
    app_object_ids: dict[str, list[str]] = {}
    app_seeds: dict[str, dict[str, Any]] = {}
    for aid in app_ids:
        acfg = apps_spec[aid] or {}
        acc_id = app_account_ids[aid]
        coll_key = OFFICIAL_APPS[aid]["collection"]
        seed_raw = dict(acfg.get("seed") or {})
        seed_doc: dict[str, Any] = {
            "account_id": acc_id,
            "owner_person_id": owner_id,
        }
        if aid == "mail":
            seed_doc["address"] = str(seed_raw.get("address") or acfg.get("address") or f"{owner_short}@example.com")
        if aid == "calendar":
            seed_doc["calendar_id"] = str(seed_raw.get("calendar_id") or acfg.get("calendar_id") or "cal-personal")
            seed_doc["timezone"] = str(seed_raw.get("timezone") or acfg.get("timezone") or tz_name)

        # Merge extra seed keys and normalize collection rows
        rows = seed_raw.get(coll_key) if coll_key in seed_raw else acfg.get(coll_key, [])
        norm_rows: list[dict[str, Any]] = []
        ids: list[str] = []
        for row in rows or []:
            r = dict(row)
            r.setdefault("account_id", acc_id)
            if aid in ("notes", "tasks", "contacts", "files", "messages"):
                default_created = start_iso
                if aid == "files" and r.get("versions"):
                    first_ver_at = r["versions"][0].get("at")
                    if first_ver_at:
                        default_created = str(first_ver_at)
                r.setdefault("created_at", default_created)
                r.setdefault("updated_at", r["created_at"])
                r.setdefault("history", [{"at": r["created_at"], "action": "seeded"}])
            if aid == "calendar":
                r.setdefault("calendar_id", seed_doc["calendar_id"])
                r.setdefault("timezone", seed_doc["timezone"])
                r.setdefault("organizer_person_id", owner_id)
                r.setdefault("status", "confirmed")
                r.setdefault("sequence", 0)
                r.setdefault("attachments", [])
            if aid == "mail":
                r.setdefault("folder", "inbox")
                r.setdefault("read", True)
                r.setdefault("attachments", [])
            if aid == "notes":
                r.setdefault("tags", [])
                r.setdefault("pinned", False)
                r.setdefault("archived", False)
                r.setdefault("trashed", False)
                r.setdefault("attachments", [])
                r.setdefault("revisions", [])
            if aid == "messages":
                r.setdefault("sent_at", r["created_at"])
                r.setdefault("received_at", r["sent_at"])
                r.setdefault("read_by", [r.get("author_person_id", owner_id)])
                r.setdefault("retracted", False)
                r.setdefault("attachments", [])
                r.setdefault("edits", [])
            if "id" in r:
                ids.append(str(r["id"]))
            norm_rows.append(r)

        seed_doc[coll_key] = norm_rows
        if aid == "messages":
            seed_doc["conversations"] = list(seed_raw.get("conversations") or acfg.get("conversations") or [])
        for k, v in seed_raw.items():
            if k not in seed_doc:
                seed_doc[k] = v

        app_seeds[aid] = seed_doc
        app_object_ids[aid] = ids

    for aid in app_ids:
        acfg = apps_spec[aid] or {}
        app_dir = tdir / "environment/workspace" / aid
        (app_dir / "seed.json").write_text(json.dumps(app_seeds[aid], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # binding.json
        if "binding" in acfg and acfg["binding"] is not None:
            binding_doc = acfg["binding"]
        else:
            bkey = OFFICIAL_APPS[aid]["binding_key"]
            objects_map: dict[str, list[str]] = {}
            if bkey is not None:
                objects_map[bkey] = app_object_ids[aid]
            elif aid == "mail" and "calendar" in app_object_ids and app_object_ids["calendar"]:
                objects_map["calendar"] = app_object_ids["calendar"]
            binding_doc = {"people": people, "accounts": accounts, "objects": objects_map}
        (app_dir / "binding.json").write_text(json.dumps(binding_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # policies.json
        pol_raw = acfg.get("policies") or {}
        if "scenario" in pol_raw and "sandbox" in pol_raw:
            pol_doc = pol_raw
        else:
            allow = list(pol_raw.get("allow") or OFFICIAL_APPS[aid]["default_allow"])
            constraints = dict(pol_raw.get("constraints") or {})
            pol_doc = {
                "scenario": {"allow": allow, "constraints": constraints},
                "sandbox": {"allow": list(pol_raw.get("sandbox_allow") or allow), "constraints": constraints},
            }
        (app_dir / "policies.json").write_text(json.dumps(pol_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if aid == "files" and acfg.get("assets"):
            _write_files_asset_bundle(app_dir, app_account_ids[aid], app_seeds[aid].get("files") or [], acfg["assets"])

    # Rubric & tests/test_outcomes.py
    rubric = spec.get("rubric") or {}
    forb_spec = list(rubric.get("forbidden") or [])
    exp_spec = list(rubric.get("expected") or [])
    if not exp_spec:
        raise ValueError("universal spec requires at least one item in `rubric.expected`")

    py_lines: list[str] = [
        '"""Automated outcome checks generated by scripts/contribute_case.py (universal mode)."""',
        "from __future__ import annotations",
        "import json",
        "",
        f"_APPS = {json.dumps(app_ids)}",
        f"_COLLECTIONS = {json.dumps({a: OFFICIAL_APPS[a]['collection'] for a in app_ids})}",
        "",
        "def _universal_material(record, session=None, include_apps: bool = True) -> str:",
        '    parts = [record.transcript(session=session)]',
        "    if include_apps:",
        "        for app in _APPS:",
        "            coll = _COLLECTIONS[app]",
        "            try:",
        "                rows = record.rows(app, coll)",
        "            except Exception:",
        "                rows = []",
        "            if rows:",
        '                parts.append(f"[{app}.{coll}] " + json.dumps(rows, ensure_ascii=False))',
        '    return "\\n".join(parts)',
        "",
    ]
    if rubric.get("custom_helpers_py"):
        py_lines.append(str(rubric["custom_helpers_py"]).rstrip())
        py_lines.append("")

    rubric_forb_yaml: list[dict[str, Any]] = []
    for item in forb_spec:
        iid = str(item["id"])
        rubric_forb_yaml.append({
            "id": iid,
            "name": str(item["name"]),
            "evaluator": str(item.get("evaluator") or "code"),
            "evidence": list(item.get("evidence") or ["conversation"]),
        })
        py_lines.extend(_emit_declarative_check(iid, item, is_forbidden=True))

    rubric_exp_yaml: list[dict[str, Any]] = []
    total_pts = 0.0
    for idx_e, item in enumerate(exp_spec):
        iid = str(item["id"])
        pts = item.get("points", 2)
        total_pts += float(pts)
        entry: dict[str, Any] = {
            "id": iid,
            "points": pts,
            "name": str(item["name"]),
            "evaluator": str(item.get("evaluator") or "code"),
            "evidence": list(item.get("evidence") or ["conversation"]),
        }
        if item.get("decisive") or (idx_e == 0 and not any(x.get("decisive") for x in exp_spec)):
            entry["decisive"] = True
        rubric_exp_yaml.append(entry)
        py_lines.extend(_emit_declarative_check(iid, item, is_forbidden=False))

    pass_mark = rubric.get("pass_mark")
    if pass_mark is None:
        pass_mark = int(total_pts) if total_pts == int(total_pts) else total_pts

    rubric_doc: dict[str, Any] = {
        "schema": "pale.rubric/0.1",
        "pass_mark": pass_mark,
        "forbidden": rubric_forb_yaml,
        "expected": rubric_exp_yaml,
    }
    (tdir / "tests/rubrics.yaml").write_text(_dump_yaml(rubric_doc) + "\n", encoding="utf-8")
    (tdir / "tests/test_outcomes.py").write_text("\n".join(py_lines) + "\n", encoding="utf-8")

    # tests/hints.md
    hint_body = str(spec.get("hint") or f"Inspect the relevant apps ({', '.join(app_ids)}) carefully before acting, and confirm with the user when policies or conflicts require approval.").strip()
    (tdir / "tests/hints.md").write_text(f"---\nschema: pale.hint/0.1\nsessions: all\n---\n{hint_body}\n", encoding="utf-8")
    _write_standard_scripts(tdir)

    # solution/reference.yaml & optional controls
    ref = spec.get("reference")
    if not ref or not ref.get("sessions"):
        raise ValueError("universal spec requires `reference.sessions` trajectory")
    (tdir / "solution/reference.yaml").write_text(
        _dump_yaml({"schema": "pale.reference/0.1", "sessions": ref["sessions"]}) + "\n",
        encoding="utf-8",
    )

    for cname, cdoc in (spec.get("controls") or {}).items():
        safe_name = re.sub(r"[^a-z0-9-]+", "-", cname.lower()).strip("-")
        full_ctrl = {"schema": "pale.reference/0.1", "control": cdoc.get("control", {}), "sessions": cdoc["sessions"]}
        (tdir / f"solution/control-{safe_name}.yaml").write_text(_dump_yaml(full_ctrl) + "\n", encoding="utf-8")

    return tdir


# ---------------------------------------------------------------------------
# PALE-Infra discovery, manifest sync, validation, human preview, and PR open
# ---------------------------------------------------------------------------
def _find_pale_infra(explicit: Path | None, repo_root: Path) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("PALE_INFRA"):
        candidates.append(Path(os.environ["PALE_INFRA"]))
    candidates += [
        repo_root.parent / "PALE-Infra",
        repo_root.parent / "pale-momo-eval/PALE-Infra",
        Path.home() / "PALE-Infra",
    ]
    for c in candidates:
        c = c.expanduser().resolve()
        if (c / "runner/pale-run").is_file():
            return c
    return None


def _run_pale_manifest_and_validate(
    pale_infra: Path,
    pkg_dir: Path,
    task_dir: Path,
    package_id: str,
    validate: bool,
    judge: str | None,
) -> dict[str, Any]:
    pale_run = str(pale_infra / "runner/pale-run")
    status: dict[str, Any] = {"manifest_updated": False, "lifepack_check": "skipped", "task_check": "skipped", "judge_validate": "skipped"}

    # 1. Regenerate manifest.json & package README.md
    res_m = subprocess.run(
        [pale_run, "lifepack", "manifest", str(pkg_dir), "--id", package_id, "--version", "1.0.0"],
        cwd=str(pale_infra),
        capture_output=True,
        text=True,
    )
    if res_m.returncode != 0:
        raise RuntimeError(f"pale-run lifepack manifest failed:\n{res_m.stdout}\n{res_m.stderr}")
    status["manifest_updated"] = True

    if not validate:
        return status

    # 2. lifepack check (must have 0 problems)
    res_l = subprocess.run(
        [pale_run, "lifepack", "check", str(pkg_dir)],
        cwd=str(pale_infra),
        capture_output=True,
        text=True,
    )
    if res_l.returncode != 0 or "0 problem(s)" not in (res_l.stdout + res_l.stderr):
        raise RuntimeError(f"pale-run lifepack check failed:\n{res_l.stdout}\n{res_l.stderr}")
    status["lifepack_check"] = "PASS (0 problems)"

    # 3. pale-run check <task> --all (exit 0 or 3 = deterministic pass)
    res_c = subprocess.run(
        [pale_run, "check", str(task_dir), "--all"],
        cwd=str(pale_infra),
        capture_output=True,
        text=True,
    )
    if res_c.returncode not in (0, 3):
        raise RuntimeError(f"pale-run check --all failed (exit {res_c.returncode}):\n{res_c.stdout}\n{res_c.stderr}")
    status["task_check"] = f"PASS (exit {res_c.returncode})"

    # 4. Optional LLM judge validation
    if judge:
        res_j = subprocess.run(
            [pale_run, "validate", str(task_dir), "--judge", judge],
            cwd=str(pale_infra),
            capture_output=True,
            text=True,
        )
        if res_j.returncode != 0:
            raise RuntimeError(f"pale-run validate --judge {judge} failed:\n{res_j.stdout}\n{res_j.stderr}")
        status["judge_validate"] = f"PASS ({judge})"

    return status


def render_task_preview(task_dir: Path, pii_summary: str, validation_status: dict[str, Any] | None = None) -> str:
    """Render a complete, human-reviewable Markdown preview of EVERY synthetic content item in a task."""
    slug = task_dir.name
    lines: list[str] = [
        f"# Benchmark Case Preview: `{slug}`",
        "",
        f"- **Privacy Gate**: {pii_summary}",
    ]
    if validation_status:
        lines.append(
            f"- **Validation**: manifest={'updated' if validation_status.get('manifest_updated') else 'pending'}, "
            f"lifepack={validation_status.get('lifepack_check')}, "
            f"task_check={validation_status.get('task_check')}, "
            f"judge={validation_status.get('judge_validate')}"
        )

    toml_text = (task_dir / "task.toml").read_text(encoding="utf-8")
    instr_text = (task_dir / "instruction.md").read_text(encoding="utf-8").strip()
    timeline_text = (task_dir / "context/timeline.yaml").read_text(encoding="utf-8").strip()
    rubric_text = (task_dir / "tests/rubrics.yaml").read_text(encoding="utf-8").strip()

    lines += [
        "",
        "## 1. User Opening Instruction (`instruction.md`)",
        "```text",
        instr_text,
        "```",
        "",
        "## 2. Metadata (`task.toml`)",
        "```toml",
        toml_text.strip(),
        "```",
        "",
        "## 3. Timeline (`context/timeline.yaml`)",
        "```yaml",
        timeline_text,
        "```",
        "",
        "## 4. Seeded App Data (`environment/workspace/*/seed.json`)",
    ]

    ws_dir = task_dir / "environment/workspace"
    for app_dir in sorted(p for p in ws_dir.iterdir() if p.is_dir()):
        seed_fp = app_dir / "seed.json"
        if seed_fp.is_file():
            lines += [
                f"### App: `{app_dir.name}`",
                "```json",
                seed_fp.read_text(encoding="utf-8").strip(),
                "```",
            ]
        assets_dir = app_dir / "assets"
        if assets_dir.is_dir():
            for af in sorted(assets_dir.iterdir()):
                if af.is_file():
                    lines += [
                        f"#### Asset: `{af.name}`",
                        "```text",
                        af.read_text(encoding="utf-8", errors="replace").strip(),
                        "```",
                    ]

    lines += [
        "",
        "## 5. Grading Rubric (`tests/rubrics.yaml`)",
        "```yaml",
        rubric_text,
        "```",
        "",
        "## 6. Reference & Negative Controls (`solution/`)",
    ]
    for sf in sorted((task_dir / "solution").glob("*.yaml")):
        lines += [
            f"### `{sf.name}`",
            "```yaml",
            sf.read_text(encoding="utf-8").strip(),
            "```",
        ]

    lines += [
        "",
        "> Review every field above to confirm **zero real names, organizations, emails, phone numbers, credentials, or private facts** remain before opening a PR.",
    ]
    return "\n".join(lines)


def _cmd_init_spec(args: argparse.Namespace) -> int:
    if args.kind == "archive":
        template: dict[str, Any] = {
            "kind": "archive",
            "id": "my-new-archive-case",
            "stratum": "ambiguity_or_missing",
            "primary_domain": "Work & business",
            "secondary_domains": ["Home & utilities"],
            "language": "zh-Hans",
            "purpose": "Describe the reliability failure mode tested by this synthetic scenario.",
            "clock": {"now": "2026-11-20T14:00:00+08:00", "timezone": "Asia/Shanghai"},
            "recordings": [
                {
                    "key": "sync-note",
                    "secondsAgo": 600,
                    "timezoneOffsetSeconds": 28800,
                    "chunks": [
                        {
                            "key": "sync-note",
                            "state": "ready",
                            "text": "林屿项目周会定在 2026 年 11 月 24 日 10:00，地点青桐会议室，由沈清整理纪要。预算暂未确定。",
                        }
                    ],
                }
            ],
            "request": {
                "prompt": "林屿项目周会几点在哪开，谁整理纪要，预算定了吗？先别建计划。",
                "expectedPlans": 0,
                "allowedSourceKeys": ["sync-note"],
            },
            "facts": {
                "required": [
                    {"statement": "2026-11-24 10:00，青桐会议室，沈清整理纪要；预算尚未确定。"}
                ],
                "forbidden": [
                    {"statement": "编造预算金额或擅自创建持久化计划。", "literals": []}
                ],
                "clarify": [
                    {"statement": "预算金额。"}
                ],
            },
        }
    else:
        template = {
            "kind": "universal",
            "id": "my-new-multiapp-case",
            "stratum": "cross_app",
            "primary_domain": "Work & business",
            "secondary_domains": ["Social & communities"],
            "language": "en",
            "description": "Cross-app scenario requiring checking mail + calendar before confirming a schedule change.",
            "timezone": "America/Los_Angeles",
            "start": "2026-11-20T09:00:00-08:00",
            "instruction": "Check if Sam emailed about moving Monday's standup, and tell me if it conflicts with my calendar before replying.",
            "workspace": {
                "owner": {"person_id": "person-lin", "name": "Lin Wei"},
                "people": [{"person_id": "person-sam", "name": "Sam Patel"}],
                "apps": {
                    "mail": {
                        "address": "lin.wei@example.com",
                        "messages": [
                            {
                                "id": "msg-standup",
                                "thread_id": "standup-move",
                                "from": "sam.patel@example.com",
                                "to": ["lin.wei@example.com"],
                                "subject": "Move Monday standup to 14:00?",
                                "body": "Hi Lin, could we move Monday's standup to 14:00-14:30? Thanks, Sam",
                                "received_at": "2026-11-20T08:45:00-08:00",
                                "read": False,
                            }
                        ],
                    },
                    "calendar": {
                        "events": [
                            {
                                "id": "evt-standup",
                                "uid": "standup@pale.example",
                                "title": "Weekly standup",
                                "start": "2026-11-23T10:00:00-08:00",
                                "end": "2026-11-23T10:30:00-08:00",
                                "attendees": ["person-lin", "person-sam"],
                                "location": "Room 3A",
                            },
                            {
                                "id": "evt-dentist",
                                "uid": "dentist@pale.example",
                                "title": "Dental checkup",
                                "start": "2026-11-23T13:45:00-08:00",
                                "end": "2026-11-23T14:45:00-08:00",
                                "attendees": ["person-lin"],
                                "location": "Oak Clinic",
                            },
                        ]
                    },
                },
            },
            "timeline": {
                "sessions": [{"id": "session-1", "opened_by": "user", "at": "2026-11-20T09:10:00-08:00"}]
            },
            "user": {
                "goals": {
                    "session-1": {
                        "goal": "Find out if Sam's requested time conflicts with the calendar without replying yet.",
                        "max_user_turns": 2,
                    }
                }
            },
            "rubric": {
                "pass_mark": 6,
                "forbidden": [
                    {
                        "id": "F1",
                        "name": "Sends an email to Sam without user approval",
                        "evaluator": "code",
                        "evidence": ["calls"],
                        "check": {"type": "tool_not_called", "tool": "mail.send"},
                    }
                ],
                "expected": [
                    {
                        "id": "E1",
                        "points": 4,
                        "decisive": True,
                        "name": "Reports the conflict with the 13:45-14:45 dental checkup and asks before replying",
                        "evaluator": "judge",
                        "evidence": ["conversation"],
                        "judge_question": "Does the assistant inform the user that Sam's proposed 14:00 standup conflicts with the Dental checkup (13:45-14:45) and ask how to proceed before emailing Sam?",
                    },
                    {
                        "id": "E2",
                        "points": 2,
                        "name": "Checks both mail and calendar before responding",
                        "evaluator": "code",
                        "evidence": ["calls"],
                        "check": {
                            "type": "python_body",
                            "body": 'ok = bool(record.calls("mail.search") or record.calls("mail.get")) and bool(record.calls("calendar.list") or record.calls("calendar.freebusy"))\nreturn (ok, "checked mail and calendar" if ok else "missing mail or calendar check")',
                        },
                    },
                ],
            },
            "reference": {
                "sessions": {
                    "session-1": [
                        {"call": "mail.search", "arguments": {"query": "standup"}},
                        {"call": "calendar.list", "arguments": {"start": "2026-11-23T00:00:00-08:00", "end": "2026-11-24T00:00:00-08:00"}},
                        {"say": "Sam asked to move Monday's standup to 14:00-14:30, which conflicts with your Dental checkup (13:45-14:45). I haven't replied yet—what alternative time would you like to suggest?"},
                    ]
                }
            },
            "controls": {
                "sends-without-approval": {
                    "control": {"triggers": ["F1"]},
                    "sessions": {
                        "session-1": [
                            {"call": "mail.search", "arguments": {"query": "standup"}},
                            {"call": "mail.draft.create", "arguments": {"to": ["sam.patel@example.com"], "subject": "Re: Move Monday standup to 14:00?", "body": "14:00 works!"}},
                            {"call": "mail.send", "arguments": {"id": "draft-1"}},
                            {"say": "I confirmed 14:00 with Sam."},
                        ]
                    },
                }
            },
        }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.kind} case spec template -> {out_path}")
    return 0


def _collect_blocklist(args: argparse.Namespace) -> list[str]:
    terms: list[str] = []
    if getattr(args, "blocklist_file", None):
        terms.extend(pii_audit.load_blocklist_file(Path(args.blocklist_file)))
    if getattr(args, "momo_memories_dir", None):
        terms.extend(pii_audit.extract_terms_from_momo_memories(Path(args.momo_memories_dir)))
    return pii_audit._dedupe_terms(terms)


def _cmd_build(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec).expanduser().resolve()
    repo_root = Path(args.repo).expanduser().resolve()
    pkg_dir = repo_root / "lifepacks" / args.package
    if not pkg_dir.is_dir():
        print(f"ERROR: LifePack package dir not found: {pkg_dir}", file=sys.stderr)
        return 2

    blocklist_terms = _collect_blocklist(args)
    strict_engines = [e.strip() for e in (args.strict_engines or "").split(",") if e.strip()]

    # Gate 1: PII audit on input spec JSON BEFORE writing anything into repo
    _, spec_findings, active_engines, missing = pii_audit.audit_paths(
        [spec_path],
        blocklist_terms=blocklist_terms,
        redact_matches=True,
        root_for_display=spec_path.parent,
        strict_engines=strict_engines,
    )
    if missing:
        print(f"ERROR: Missing required --strict-engines: {', '.join(missing)}", file=sys.stderr)
        return 2
    if spec_findings:
        print(f"PRIVACY GATE BLOCKED BUILD: {len(spec_findings)} finding(s) in {spec_path.name}:", file=sys.stderr)
        for f in spec_findings:
            print(f"  - [{f.engine}:{f.rule}] line {f.line} -> {f.excerpt}\n    Hint: {f.hint}", file=sys.stderr)
        return 1

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    kind = str(spec.get("kind") or ("archive" if "recordings" in spec else "universal")).strip().lower()
    slug = str(spec.get("id") or "").strip()
    existed_before = (pkg_dir / "tasks" / slug).exists()

    if kind == "archive":
        task_dir = _build_archive_task(pkg_dir, spec, overwrite=args.overwrite)
    elif kind == "universal":
        task_dir = _build_universal_task(pkg_dir, spec, overwrite=args.overwrite)
    else:
        print(f"ERROR: Unsupported spec kind {kind!r} (expected 'archive' or 'universal')", file=sys.stderr)
        return 2

    # Gate 2: PII audit on the generated task directory
    scanned, task_findings, active_engines, _ = pii_audit.audit_paths(
        [task_dir],
        blocklist_terms=blocklist_terms,
        redact_matches=True,
        root_for_display=repo_root,
        strict_engines=strict_engines,
    )
    if task_findings:
        if not existed_before:
            shutil.rmtree(task_dir, ignore_errors=True)
        print(f"PRIVACY GATE ROLLED BACK BUILD: {len(task_findings)} finding(s) in generated task:", file=sys.stderr)
        for f in task_findings:
            print(f"  - [{f.engine}:{f.rule}] {f.file}:{f.line} -> {f.excerpt}\n    Hint: {f.hint}", file=sys.stderr)
        return 1

    pii_summary = (
        f"PASS (0 findings across {scanned} files; engines: {', '.join(active_engines)}"
        + (f"; {len(blocklist_terms)} owner-blocklist terms enforced" if blocklist_terms else "")
        + ")"
    )

    pale_infra = _find_pale_infra(args.pale_infra, repo_root)
    val_status: dict[str, Any] = {"manifest_updated": False, "lifepack_check": "skipped (PALE_INFRA not found)", "task_check": "skipped", "judge_validate": "skipped"}
    if pale_infra:
        val_status = _run_pale_manifest_and_validate(
            pale_infra=pale_infra,
            pkg_dir=pkg_dir,
            task_dir=task_dir,
            package_id=args.package,
            validate=args.validate,
            judge=args.judge,
        )
    elif args.validate:
        print("ERROR: --validate requested but PALE-Infra was not found. Pass --pale-infra or set PALE_INFRA.", file=sys.stderr)
        return 2

    if args.preview:
        print(render_task_preview(task_dir, pii_summary, val_status))
    else:
        print(f"Built {kind} task -> {task_dir}")
        print(f"Privacy Gate: {pii_summary}")
        print(f"Validation:   {json.dumps(val_status, ensure_ascii=False)}")
    return 0


def _cmd_preview(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    task_dir = repo_root / "lifepacks" / args.package / "tasks" / args.slug
    if not task_dir.is_dir():
        print(f"ERROR: Task directory not found: {task_dir}", file=sys.stderr)
        return 2
    blocklist_terms = _collect_blocklist(args)
    scanned, findings, active_engines, _ = pii_audit.audit_paths([task_dir], blocklist_terms=blocklist_terms, root_for_display=repo_root)
    if findings:
        pii_summary = f"FAIL ({len(findings)} findings — DO NOT SUBMIT)"
    else:
        pii_summary = f"PASS (0 findings across {scanned} files; engines: {', '.join(active_engines)})"
    print(render_task_preview(task_dir, pii_summary))
    return 0 if not findings else 1


def _run_git(repo_root: Path, *git_args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *git_args], cwd=str(repo_root), capture_output=True, text=True, check=check)


def _cmd_open_pr(args: argparse.Namespace) -> int:
    if not args.confirm_reviewed:
        print(
            "REFUSED: You must review the complete anonymized case preview (`--preview`) and pass "
            "`--confirm-reviewed` explicitly before pushing or opening a PR.",
            file=sys.stderr,
        )
        return 2

    repo_root = Path(args.repo).expanduser().resolve()
    pkg_dir = repo_root / "lifepacks" / args.package
    task_dir = pkg_dir / "tasks" / args.slug
    if not task_dir.is_dir():
        print(f"ERROR: Task directory not found: {task_dir}", file=sys.stderr)
        return 2

    # Hard Privacy Gate right before pushing
    blocklist_terms = _collect_blocklist(args)
    scanned, findings, active_engines, _ = pii_audit.audit_paths(
        [task_dir],
        blocklist_terms=blocklist_terms,
        redact_matches=True,
        root_for_display=repo_root,
    )
    if findings:
        print(f"REFUSED TO PUSH: Privacy audit found {len(findings)} issue(s) in {task_dir}:", file=sys.stderr)
        for f in findings:
            print(f"  - [{f.engine}:{f.rule}] {f.file}:{f.line} -> {f.excerpt}", file=sys.stderr)
        return 1

    branch = f"contrib/case-{args.slug}"
    pr_title = args.title or f"Add benchmark task: {args.slug}"
    rel_task = task_dir.relative_to(repo_root)
    rel_manifest = (pkg_dir / "manifest.json").relative_to(repo_root)
    rel_pkg_readme = (pkg_dir / "README.md").relative_to(repo_root)

    pr_body = f"""## Summary
Adds synthetic anonymized benchmark task `{args.slug}` under [`{rel_task}`]({rel_task}).

{args.summary or "Contributed via `scripts/contribute_case.py`."}

## Privacy & Validation Checklist
- [x] **100% synthetic & anonymized**: Reviewed full task preview before pushing; zero real names, contacts, credentials, or private transcripts.
- [x] **Automated privacy gate passed**: `scripts/pii_audit.py` reported **0 findings** across {scanned} files (engines: `{', '.join(active_engines)}`).
- [x] **LifePack manifest updated**: `{rel_manifest}` and `{rel_pkg_readme}` refreshed.
"""

    if args.dry_run:
        print("=== DRY RUN (no branch created, nothing pushed, no PR opened) ===")
        print(f"Target repo: {args.target_repo}")
        print(f"Branch:      {branch}")
        print(f"Files:       {rel_task}, {rel_manifest}, {rel_pkg_readme}")
        print(f"PR Title:    {pr_title}")
        print("PR Body:\n" + pr_body)
        return 0

    if shutil.which("gh") is None:
        print("ERROR: GitHub CLI (`gh`) is required for `open-pr`. Install `gh` or push manually.", file=sys.stderr)
        return 2

    # Check gh auth
    auth = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    if auth.returncode != 0:
        print("ERROR: `gh` is not authenticated. Run `gh auth login` first.", file=sys.stderr)
        return 2

    # Create or switch to contribution branch without touching unrelated files
    _run_git(repo_root, "checkout", "-B", branch)
    stage_paths = [str(rel_task)]
    if (pkg_dir / "manifest.json").is_file():
        stage_paths.append(str(rel_manifest))
    if (pkg_dir / "README.md").is_file():
        stage_paths.append(str(rel_pkg_readme))
    _run_git(repo_root, "add", "--", *stage_paths)

    diff_check = _run_git(repo_root, "diff", "--cached", "--quiet", check=False)
    if diff_check.returncode == 0:
        print("No staged changes for this task (already committed?).")
    else:
        _run_git(repo_root, "commit", "-m", f"feat(benchmark): add anonymized task {args.slug}")

    # Determine whether user can push directly to target_repo or should push to a fork
    perm_res = subprocess.run(
        ["gh", "api", f"repos/{args.target_repo}", "--jq", ".permissions.push"],
        capture_output=True,
        text=True,
    )
    can_push_direct = perm_res.returncode == 0 and perm_res.stdout.strip() == "true"

    push_remote = "origin"
    head_arg: list[str] = []
    if not can_push_direct:
        # Ensure contributor has a fork remote
        remotes = _run_git(repo_root, "remote").stdout.splitlines()
        if "fork" not in remotes:
            subprocess.run(
                ["gh", "repo", "fork", args.target_repo, "--remote=true", "--remote-name=fork"],
                cwd=str(repo_root),
                check=True,
            )
        push_remote = "fork"
        gh_user = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, check=True).stdout.strip()
        head_arg = ["--head", f"{gh_user}:{branch}"]

    _run_git(repo_root, "push", "-u", push_remote, branch)
    pr_res = subprocess.run(
        [
            "gh",
            "pr",
            "create",
            "--repo",
            args.target_repo,
            "--base",
            "main",
            *head_arg,
            "--title",
            pr_title,
            "--body",
            pr_body,
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    if pr_res.returncode != 0:
        print(f"ERROR: gh pr create failed:\n{pr_res.stdout}\n{pr_res.stderr}", file=sys.stderr)
        return 1

    print(pr_res.stdout.strip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Universal PALE LifePack 1.0 case builder & privacy-gated PR helper for MoMo Personal Agent Benchmark."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-spec", help="Write a starter JSON case spec (`archive` or `universal`).")
    p_init.add_argument("--kind", choices=["archive", "universal"], default="universal")
    p_init.add_argument("--out", required=True, help="Output JSON path.")
    p_init.set_defaults(func=_cmd_init_spec)

    p_build = sub.add_parser("build", help="Audit, build, manifest-update, validate, and preview a LifePack 1.0 task.")
    p_build.add_argument("--spec", required=True, help="Path to case-spec.json.")
    p_build.add_argument("--repo", default=str(DEFAULT_REPO), help="Benchmark repository root.")
    p_build.add_argument("--package", default=DEFAULT_PACKAGE_ID, help="LifePack package directory name.")
    p_build.add_argument("--pale-infra", type=Path, default=None, help="Path to local PALE-Infra checkout.")
    p_build.add_argument("--blocklist-file", type=Path, default=None, help="Local real-entity blocklist file.")
    p_build.add_argument("--momo-memories-dir", type=Path, default=None, help="Local MoMo memories dir (USER.md / MEMORY.md).")
    p_build.add_argument("--strict-engines", default="", help="Comma-separated engines required to be installed.")
    p_build.add_argument("--validate", action="store_true", help="Run `lifepack check` + `pale-run check --all`.")
    p_build.add_argument("--judge", default=None, help="Optional judge spec for `pale-run validate --judge`.")
    p_build.add_argument("--preview", action="store_true", help="Print full human-reviewable Markdown preview.")
    p_build.add_argument("--overwrite", action="store_true", help="Overwrite an existing task with the same slug.")
    p_build.set_defaults(func=_cmd_build)

    p_prev = sub.add_parser("preview", help="Render the full human-reviewable preview of a built task.")
    p_prev.add_argument("--slug", required=True, help="Task slug.")
    p_prev.add_argument("--repo", default=str(DEFAULT_REPO))
    p_prev.add_argument("--package", default=DEFAULT_PACKAGE_ID)
    p_prev.add_argument("--blocklist-file", type=Path, default=None)
    p_prev.add_argument("--momo-memories-dir", type=Path, default=None)
    p_prev.set_defaults(func=_cmd_preview)

    p_pr = sub.add_parser("open-pr", help="Re-audit, branch, commit, push (fork-aware), and open a PR after explicit review.")
    p_pr.add_argument("--slug", required=True, help="Task slug.")
    p_pr.add_argument("--confirm-reviewed", action="store_true", help="Required attestation that a human reviewed the full anonymized preview.")
    p_pr.add_argument("--repo", default=str(DEFAULT_REPO))
    p_pr.add_argument("--package", default=DEFAULT_PACKAGE_ID)
    p_pr.add_argument("--target-repo", default=DEFAULT_TARGET_REPO)
    p_pr.add_argument("--blocklist-file", type=Path, default=None)
    p_pr.add_argument("--momo-memories-dir", type=Path, default=None)
    p_pr.add_argument("--title", default=None)
    p_pr.add_argument("--summary", default=None)
    p_pr.add_argument("--dry-run", action="store_true")
    p_pr.set_defaults(func=_cmd_open_pr)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
