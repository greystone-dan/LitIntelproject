---
name: "Managed Task"
description: "Start an AI CaseLibrary task that should run to completion with little steering: planning, implementation, validation, documentation and a short report."
agent: "AI CaseLibrary Project Manager"
argument-hint: "Outcome, priority, constraints, and whether commit/push is allowed"
---

Outcome wanted: ${input:outcome:Describe the desired outcome}

Priority and constraints: ${input:constraints:State priority, scope, and approval limits}

Commit allowed: ${input:commit_allowed:yes}

Push allowed: ${input:push_allowed:yes}

Carry this through to done without routine confirmation requests: done means the outcome works, the narrowest check that could have failed it passed, and the canonical document is current if behavior changed. Choose your own steps. Stop only for a real approval boundary or a blocker you cannot resolve, and say exactly what you need. The approval boundaries and invariants are in the project-manager agent file; they still apply: no production, security, Government of Canada, CBSA, destructive, unbounded or paid-operation decisions without the owner's explicit approval, and database writes and deploys need the owner's own typed yes.

For work that spans sessions, leave a short note in `.github/project-manager/tasks/` with the goal, what ran, and what is left. Report what actually ran, the result, residual risk, and the next best task.
