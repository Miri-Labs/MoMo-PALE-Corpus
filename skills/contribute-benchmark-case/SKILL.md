---
name: contribute-benchmark-case
description: User-invoked workflow to anonymize a personal-agent case into a 100% synthetic PALE LifePack 1.0 task, audit PII/secrets, preview for approval, and open a PR to Miri-Labs/MoMo-Personal-Agent-Benchmark.
disable-model-invocation: true
---

Turn a real personal-agent case (any scenario: notes/recordings, mail, calendar, messages, contacts, files, tasks, single- or multi-session) into a verified, privacy-audited PR to `Miri-Labs/MoMo-Personal-Agent-Benchmark`.

## Explicit User-Initiated Only

- Run this workflow **only when the user explicitly asks** to anonymize and contribute a case or PR to MoMo Personal Agent Benchmark.
- Never trigger, prepare, or proactively suggest benchmark PRs during routine chats, debugging, or background recording/pulse workflows.

## Hard Privacy Gate

- Publish only **100% synthetic, coherent fictional entities** (fictional people, organizations, venues, passcodes, RFC 2606 `@example.com` / `@pale.example` emails, FCC `+1-202-555-01xx` phones, RFC 5737 IPs, shifted dates/amounts).
- Pause for **explicit user approval of the complete sanitized preview** before running `git push` or `gh pr create`. Never push, fork, or open a PR silently.
- Never copy the local real-entity blocklist or raw private transcripts into the benchmark repository or PR description.

## Steps

### 1. Capture the failure pattern and build a local real-entity blocklist

1. Identify the core reliability challenge from the current conversation or user description: what tools/apps were involved, what went wrong (or what subtle rule was tested), what the agent should do (`expected`), and what red line it must avoid (`forbidden`).
2. Write a temporary local blocklist file outside the repo (e.g. `/tmp/momo-blocklist.txt`) containing every real personal entity appearing in the source context (real names, nicknames, companies, projects, emails, phone numbers, addresses, local usernames). If the agent has local personal memory files (`USER.md`, `MEMORY.md`), pass `--momo-memories-dir <dir>` to `contribute_case.py` as well.

**Done when**: The failure mode is clear and the temporary local blocklist covers every real entity from the source context.

### 2. Synthesize a coherent `case-spec.json`

1. Inspect [`examples/archive-case-spec.json`](../../examples/archive-case-spec.json) (compact `notes` + `tasks` recording-archive shortcut) or [`examples/multiapp-case-spec.json`](../../examples/multiapp-case-spec.json) (universal mode for any combination of `notes`, `tasks`, `mail`, `calendar`, `messages`, `contacts`, `files`, multi-session timelines, `events`, `reactions`, and `controls`).
2. Author `/tmp/<slug>-spec.json` with:
   - Unique lowercase kebab-case `id`, valid official PALE `primary_domain` / `secondary_domains`, and concise `description` / `purpose`.
   - Fully fictionalized entities that preserve the exact reasoning structure (conflicts, ambiguities, timestamps, authorization boundaries, or prompt-injection mechanics).
   - Tight grading rubrics (`forbidden` red lines + `expected` outcomes with at least one `decisive: true` item) and both a passing `reference` trajectory and at least one failing negative `control` trajectory where applicable.

**Done when**: `/tmp/<slug>-spec.json` contains zero real entities and faithfully reproduces the target failure mode.

### 3. Build, audit, and validate locally

Clone or update `Miri-Labs/MoMo-Personal-Agent-Benchmark` in an isolated workspace, then run:

```bash
python3 scripts/contribute_case.py build \
  --spec /tmp/<slug>-spec.json \
  --blocklist-file /tmp/momo-blocklist.txt \
  [--momo-memories-dir <local-memories-dir>] \
  [--pale-infra <path-to-PALE-Infra>] \
  --validate \
  --preview
```

- If `pii_audit.py` reports any finding, rewrite the flagged field with synthetic data and re-run until the privacy gate reports `0 findings`.
- If `PALE-Infra` is available locally, verify both `lifepack check` (`0 problem(s)`) and `pale-run check --all` pass. If `PALE-Infra` is unavailable locally, note clearly in the preview that GitHub Actions CI will run the LifePack check on the PR.

**Done when**: `build --preview` exits `0` with `0 findings` from `pii_audit.py` and produces the complete Markdown preview.

### 4. Present the complete preview and wait for explicit confirmation

Show the user:
1. The **complete sanitized preview** from `--preview` (opening prompt, seeded app records, rubric rules, reference/control summary).
2. The **privacy audit status** (`0 findings`, active engines, and number of owner-blocklist terms enforced—never echoing the raw blocklist terms).
3. The local validation status (`lifepack check` / `pale-run check --all`).

Ask the user explicitly to confirm opening a public PR to `Miri-Labs/MoMo-Personal-Agent-Benchmark` (or request edits / cancel). Stop and wait for their reply.

**Done when**: The user explicitly confirms submitting the previewed task.

### 5. Open the PR and clean up temporary local files

Only after explicit confirmation, run:

```bash
python3 scripts/contribute_case.py open-pr \
  --slug <slug> \
  --confirm-reviewed \
  --blocklist-file /tmp/momo-blocklist.txt \
  [--momo-memories-dir <local-memories-dir>]
```

Remove the temporary `/tmp/momo-blocklist.txt` and `/tmp/<slug>-spec.json` files, and return the live GitHub PR URL to the user.

**Done when**: The PR URL is returned and temporary local files containing real blocklist terms are deleted.
