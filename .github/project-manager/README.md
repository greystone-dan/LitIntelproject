# Project Manager Agent Workflow

Use the workspace-level **AI CaseLibrary Project Manager** agent for a bounded
outcome that should be planned, implemented, validated, documented, and handed
off with less conversational steering.

For autonomous execution, invoke the `managed-task` prompt and provide the
outcome, constraints, commit permission, and push permission. The agent carries
the task through to done on its own and stops only at a real approval boundary
or a blocker.

## Start A Task

1. Select the project-manager agent in VS Code chat, or invoke the
   `managed-task` prompt.
2. State the desired outcome, priority, constraints, and whether the agent may
   commit or push after validation.
3. For work that must survive a session boundary, the agent keeps a short note in
   `.github/project-manager/tasks/` (`TASK_TEMPLATE.md` is optional).
4. The agent chooses one owning surface, records a falsifiable hypothesis, and
   runs the narrowest relevant check before expanding work.

Task files are working records. Remove completed records once their evidence is
captured in canonical documentation and no current reference depends on them; do
not use them as a replacement for `CHANGELOG.md`, generated references, or source
provenance.

## Statuses

| Status | Meaning |
| --- | --- |
| `planned` | Outcome is recorded but implementation has not started |
| `in-progress` | One owned slice is actively being changed and validated |
| `blocked` | A concrete dependency, failed check, or approval decision prevents safe progress |
| `deferred` | Work is intentionally postponed with a recorded reason and next trigger |
| `complete` | Acceptance criteria are met and evidence is recorded |

## Authority And Handoff

The agent reads `SYSTEM_REFERENCE.md`, `DOCS_INDEX.md`,
`.github/copilot-instructions.md`, `docs/internal/OVERNIGHT.md`, and the relevant Swimm map
before changing an owned surface. Use `docs/internal/SWIMM_AND_PROJECT_MANAGER_TRANSITION.md`
for the transition contract and [Product North Star and Future State](../../.swm/future-state.north-star.sw.md)
for future direction.

Update the canonical system document when a change alters behavior, ownership,
operations, or workflow, and a Swimm walkthrough only when the change makes it
wrong. Generated API, schema, script-catalog, and work-history documents must be
regenerated from their sources, never hand-edited.

## Completion Standard

A task is complete only when it names the files changed, the focused validation
that actually ran, the result, residual risk, and the next bounded task. A
preflight, static review, or documentation check does not prove a bulk job,
browser journey, migration, or deployment succeeded.

`scripts/evidence_gate.py` and `scripts/agent_harness.py` remain available as
optional tools for checking a run's evidence. No task is required to use them.
