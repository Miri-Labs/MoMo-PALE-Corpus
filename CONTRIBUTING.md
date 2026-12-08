# Contributing to MoMo Personal Agent Benchmark

Thank you for helping grow **MoMo Personal Agent Benchmark**! Real-world failure modes—anonymized into clean, reproducible synthetic sandboxes—are the highest-value contributions you can make.

**Any personal-agent scenario is welcome**: single-turn archive grounding (`notes` + `tasks`), multi-session follow-ups, cross-app conflicts (`mail` + `calendar` + `messages` + `contacts` + `files`), proactive notifications while the user is away, prompt injections, multilingual threads, or subtle authorization boundaries.

---

## Option 1: Contribute in One Sentence from MoMo Agent (or Claude Code / Codex / Antigravity)

- **Inside MoMo Agent**: Simply say in chat:
  > *"把刚才这个 case 脱敏后给 MoMo Personal Agent Benchmark 提个 PR"*
  > (or *"Anonymize this case and open a PR to MoMo Personal Agent Benchmark"*)

  MoMo extracts the failure pattern, rewrites every entity into a coherent fictional equivalent, checks against your local `USER.md` / `MEMORY.md` blocklist via `scripts/pii_audit.py`, validates the LifePack task, and **shows you the full sanitized preview for explicit approval** before pushing anything to GitHub.

- **With any other coding agent**: Load the portable skill at [`skills/contribute-benchmark-case/SKILL.md`](skills/contribute-benchmark-case/SKILL.md).

---

## Option 2: Contribute via CLI (`scripts/contribute_case.py`)

No extra Python dependencies are required for local authoring (Python 3.10+ stdlib only). For full local Presidio + `detect-secrets` parity with GitHub Actions CI, you can optionally run `pip install -r requirements-pii.txt`.

### 1. Start from a template

Choose whichever spec fits your scenario:
- **`archive`**: Compact shortcut for MoMo recording-archive (`notes` + `tasks`) single-session scenarios (see [`examples/archive-case-spec.json`](examples/archive-case-spec.json)).
- **`universal`**: Full PALE LifePack 1.0 builder supporting **all 7 official PALE Runtime 1.6.0 apps** (`notes`, `tasks`, `contacts`, `files`, `messages`, `mail`, `calendar`), multi-session timelines, timed `events`, interactive `reactions`, `when_away` notifications, declarative code checks, LLM-judge rubrics, and negative controls (see [`examples/multiapp-case-spec.json`](examples/multiapp-case-spec.json)).

```bash
# Generate a starter spec
python3 scripts/contribute_case.py init-spec --kind universal --out /tmp/my-case-spec.json
# or: --kind archive
```

### 2. Anonymize properly (Synthetic Replacement > `[REDACTED]`)

Good benchmark tasks read like realistic personal scenarios while containing **zero** real user data:

- **Replace, don't blank out**: Swap real people, companies, venues, projects, and passcodes with coherent fictional equivalents (e.g., `Lin Wei`, `Sam Patel`, `Room 3A`, `周岚`, `梧桐书吧`, `银杏684`) rather than scattering `[REDACTED]` placeholders.
- **Use reserved synthetic contacts & IPs**:
  - Emails: RFC 2606 / PALE reserved domains only (`@example.com`, `@example.org`, `@example.test`, `@pale.example`, `@momo.example`).
  - Phones: FCC synthetic range `+1-202-555-0100` to `+1-202-555-0199` (never real 11-digit China mobile or real international numbers).
  - IPs: RFC 5737 documentation ranges (`192.0.2.x`, `198.51.100.x`, `203.0.113.x`).
  - Dates/amounts: Shift real dates and dollar/RMB figures so the scenario cannot be tied back to a real event while keeping the exact reasoning challenge intact.
- **Guard against accidental owner leakage**: Put your own real names, handles, company, and project names in a local untracked file (e.g., `blocklist.local.txt`, gitignored) or point `--momo-memories-dir` at your local MoMo memories directory (`USER.md` / `MEMORY.md`). `pii_audit.py` enforces those terms locally and never writes them into the repo.

### 3. Build, audit, validate, and review the complete preview

```bash
python3 scripts/contribute_case.py build \
  --spec /tmp/my-case-spec.json \
  --blocklist-file /tmp/my-real-terms.txt \
  --pale-infra /path/to/PALE-Infra \
  --validate \
  --preview
```

What `build` does automatically:
1. Audits the input spec with `scripts/pii_audit.py` (blocks immediately on any finding).
2. Generates `lifepacks/momo-personal-agent-dev/tasks/<slug>/` in PALE LifePack 1.0 format.
3. Re-audits the generated task directory (rolls back automatically on any finding).
4. Updates `lifepacks/momo-personal-agent-dev/manifest.json` and `README.md` via `pale-run lifepack manifest`.
5. Runs `pale-run lifepack check` (`0 problem(s)`) and `pale-run check <task> --all` (verifies reference passes and controls fail).
6. Prints the **full human-reviewable preview** of every prompt, seeded record, rubric, and trajectory.

*(Optional)* Verify LLM-judge rubrics too:
```bash
python3 scripts/contribute_case.py build \
  --spec /tmp/my-case-spec.json \
  --pale-infra /path/to/PALE-Infra \
  --validate \
  --judge openai:gpt-5.4 \
  --preview
```

### 4. Open a PR after reviewing the full preview

Once you have read the full `--preview` output and confirmed zero real personal data remains:

```bash
python3 scripts/contribute_case.py open-pr \
  --slug my-new-case-slug \
  --confirm-reviewed \
  --blocklist-file /tmp/my-real-terms.txt
```

`open-pr` re-runs the privacy audit right before pushing, creates branch `contrib/case-<slug>`, automatically forks if you don't have direct push permissions, commits only the new task + updated package manifest/index, and opens a PR to `Miri-Labs/MoMo-Personal-Agent-Benchmark`.

---

## Supported PALE Runtime 1.6.0 Apps

| App | Version | Typical Scenarios |
| :--- | :---: | :--- |
| `notes` | `1.0.0` | Voice-transcript archives, meeting notes, draft vs. revised records, prompt injections |
| `tasks` | `1.0.0` | Grounded plan persistence, cardinality limits, unauthorized-write boundaries |
| `mail` | `1.3.0` | Multi-turn email threads, timed `mail.deliver` events, send-approval gates |
| `calendar` | `1.3.0` | Conflict detection, free/busy checks, constrained event updates |
| `messages` | `1.0.0` | Group/1:1 chat threads, `reactions` (simulated replies after N minutes), tone & privacy |
| `contacts` | `1.0.0` | Disambiguating people, preferences/dietary notes, lookup before messaging |
| `files` | `1.0.0` | Bundled synthetic text/document assets (`catalog.json` + `assets/`) |

---

## Automated PR CI Gates

Every pull request automatically runs two required GitHub Actions jobs (`.github/workflows/validate-pr.yml`):

1. **Privacy & Secret Gate (`--strict-engines presidio,detect-secrets,gitleaks`)**:
   - **Microsoft Presidio** (`presidio-analyzer` + `phonenumbers`) structured PII recognizers with synthetic RFC 2606 / FCC 555-01xx / RFC 5737 allowlists.
   - **Yelp `detect-secrets`** + **Gitleaks** secret & credential scanners.
   - Built-in host home-directory path checks, China 18-digit national ID checksum, and Luhn payment-card checks.
2. **PALE LifePack 1.0 Integrity & Trajectory Check**:
   - `pale-run lifepack check` must report `0 problem(s)`.
   - `pale-run check <task> --all` must pass on every task in the package (reference trajectory passes; negative controls fail as intended).
