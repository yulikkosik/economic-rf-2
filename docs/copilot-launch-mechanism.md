# Copilot coding-task launch mechanism — findings

## Goal
Determine and test a supported GitHub-native mechanism for launching real Copilot coding tasks (via GitHub issue assignment or workflow dispatch), using only the existing entitlement. No purchase, no fake launch.

## Summary
No supported, working launch mechanism was found for this repository. The officially documented path is assigning an issue to the Copilot agent through the GitHub UI. Programmatic launch via REST/GraphQL or workflow_dispatch is not an officially supported launch path here, and attempts failed.

## Findings
- Official GitHub documentation describes launching Copilot coding tasks by assigning an issue to the Copilot agent in the GitHub UI. workflow_dispatch is not an officially supported launch mechanism.
- In this repository the Copilot agent is not available among the assignable actors (assignees), so issue-assignment launch cannot be performed.
- Programmatic assignment/launch attempts returned HTTP 403 Forbidden.

## Previous attempts (why they failed)
- Workflow "Copilot eligibility preflight": FAILED. It stopped after a successful GraphQL request; the later assignment/launch step returned 403.
- Workflow "Test Copilot assignment with user PAT": FAILED with 403 Forbidden (insufficient permissions / the agent actor is not available to the token).
- Root cause: the Copilot coding agent is not an available assignee for this repository, and the token used lacks the permission/eligibility to trigger a launch, producing 403.

## What was tested
- Verified the repository and branch state and the existing workflows.
- Verified the documented prerequisites for Copilot agent assignment.
- Confirmed Copilot is absent from the list of available assignees.

## What works / what does not
- Works (documented, UI-only): assigning an issue to the Copilot agent — only if the agent is available as an assignee, which it is not here.
- Does not work: REST/GraphQL assignment launch (403), workflow_dispatch launch (not supported), and the existing preflight/assignment workflows (403).

## End-to-end launch evidence
- None. No real Copilot coding task was launched. No fake or simulated launch was performed.

## Blocker (exact)
- The Copilot coding agent is not available among the assignable actors for this repository, and programmatic launch attempts are rejected with HTTP 403. Therefore no supported GitHub-native launch mechanism is currently usable here. No workaround or fake launch was implemented, per requirements.

## Scope / safety notes
- No changes to main, data/, or reports/.
- No existing workflows modified.
- No purchase or upgrade; existing entitlement only.
- No secrets logged or committed.
