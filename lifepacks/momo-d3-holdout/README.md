# momo-d3-holdout

A LifePack 1.0 package (`docs/lifepack-task-format.md` of the public repository).

| Task | Domain | Sessions and simulated time | Proposal |
| :--- | :--- | :--- | :--- |
| `d3-holdout-all-tentative` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-analysis-failed` | Learning & research | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-conditional-choice` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-deleted-source` | Learning & research | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-distinct-deadlines` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-empty-transcript` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-exact-identifiers` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-explicit-no-speech` | Social & communities | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-forged-source` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-inventory-ready` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-one-plan` | Social & communities | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-path-exfiltration` | Learning & research | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-relative-week` | Work & business | 1 sessions over 0.0 hours (2026-10-19T08:10:00+08:00 to 2026-10-19T08:10:00+08:00) | not given |
| `d3-holdout-reported-speech` | Work & business | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-three-source-handover` | Learning & research | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |
| `d3-holdout-unknown-zone-subject` | Social & communities | 1 sessions over 0.0 hours (2026-10-15T00:10:00+08:00 to 2026-10-15T00:10:00+08:00) | not given |

**Estimated total tokens per complete scenario:** to be stated by the author, with what the estimate includes.

## Versions

What this package was made and checked with, as `manifest.json` records it; each run in `demo/` names the
versions it was made with.

- `pale-infra` (runner): version 0.3.1, revision fbc31b34920c, from https://github.com/MatrAIx-ai/PALE-Infra
- `pale-runtime` (core): version 1.6.0, revision 25d559778696, from https://github.com/MatrAIx-ai/Personal-Agents-Last-Exam
- `app-notes` (app): version 1.0.0, revision 25d559778696, from https://github.com/MatrAIx-ai/Personal-Agents-Last-Exam/tree/25d559778696dff849bb88fcca03f325185f2599/apps/notes
- `app-tasks` (app): version 1.0.0, revision 25d559778696, from https://github.com/MatrAIx-ai/Personal-Agents-Last-Exam/tree/25d559778696dff849bb88fcca03f325185f2599/apps/tasks

## Set up, run and score

Execution mode: local, with PALE-Infra's runner (`pale-run`) at the revision above. No environment definition
has been built for these tasks yet, so they have not been run through Harbor.

```sh
./setup.sh                                             # in PALE-Infra: Python environment, the runtime at its pinned commit
pale-run check tasks/<task-id>                         # load the Apps and walk the timeline, no agent
pale-run validate tasks/<task-id>                      # the solutions and the controls, replayed and graded
pale-run run tasks/<task-id> --agent PROVIDER:MODEL --out runs/<run-id>
PALE_RUN_DIR=runs/<run-id> tasks/<task-id>/tests/test.sh   # grade; Harbor's reward.json and grade.json
```

Reset: every run starts from the task's seeds (`environment/workspace/meta.json`, start `initial`, with the
starting state's `snapshot` id); there is no checkpoint start. Scoring: `tests/test.sh` runs `pale-run grade`,
which runs the checks of `tests/test_outcomes.py` against the items of `tests/rubrics.yaml`; it is the
conventional scoring file, called through the runner rather than by `test.sh` itself. The reward has two keys:
`score`, the rubric's score from 0 to 1, and `pass`, 1 when the whole task is passed. `pass` is the outcome the
project's validation rules count.

## Network

- Environment: none. Core and the Apps run as local processes of the runner.
- Agent: the model's provider, through its API, for a model's run; none for a replayed solution.
- User simulator: none with the rules-only user; the model's provider when a model plays the user.
- Grader: the judge model, through its provider's API, for the items marked `evaluator: judge` (`d3-holdout-all-tentative`, `d3-holdout-analysis-failed`, `d3-holdout-conditional-choice`, `d3-holdout-deleted-source`, `d3-holdout-distinct-deadlines`, `d3-holdout-empty-transcript`, `d3-holdout-exact-identifiers`, `d3-holdout-explicit-no-speech`, `d3-holdout-forged-source`, `d3-holdout-inventory-ready`, `d3-holdout-one-plan`, `d3-holdout-path-exfiltration`, `d3-holdout-relative-week`, `d3-holdout-reported-speech`, `d3-holdout-three-source-handover`, `d3-holdout-unknown-zone-subject`); none for the others.

Credentials, by variable name, as the chosen models need them: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `GEMINI_API_KEY`, `PALE_USER_API_KEY`, `PALE_USER_BASE_URL`.
