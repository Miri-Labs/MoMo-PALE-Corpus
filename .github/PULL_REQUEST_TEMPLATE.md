## Summary

- **Task slug(s)**: `...`
- **Scenario type**: `archive` (Notes + Tasks) / `universal` (list apps: `mail`, `calendar`, `messages`, `contacts`, `files`, `notes`, `tasks`)
- **What failure mode or capability this tests**:

## Privacy & Anonymization Checklist (Required)

- [ ] **100% synthetic entities**: All real names, organizations, projects, dates/locations (if identifying), emails, phone numbers, IDs, and credentials were replaced with coherent fictional equivalents (not raw transcripts or bare `[REDACTED]` stubs).
- [ ] **Owner-entity blocklist verified**: Checked against my own personal details (`--blocklist-file` or `--momo-memories-dir`).
- [ ] **Full preview reviewed by a human**: I reviewed the complete anonymized task output before opening this PR.
- [ ] **Privacy gate passed**: `python3 scripts/pii_audit.py lifepacks/momo-personal-agent-dev/tasks/<slug>` reported `0 findings`.

## Validation Checklist

- [ ] `manifest.json` and `lifepacks/momo-personal-agent-dev/README.md` updated (`pale-run lifepack manifest`).
- [ ] `pale-run lifepack check lifepacks/momo-personal-agent-dev` reported `0 problem(s)`.
- [ ] `pale-run check lifepacks/momo-personal-agent-dev/tasks/<slug> --all` passed (reference trajectory passes, negative controls fail as expected).
- [ ] *(Optional)* `pale-run validate <task> --judge <model>` verified semantic judge rubrics.
