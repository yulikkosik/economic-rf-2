# NEON-RECEIVER-ADMISSION-01 (#65)

First slice: validate an explicit task ID and approved payload digest without accepting commands or prompts from callers. This folder is deliberately outside `.github/workflows`; committing it does not create a workflow, add secrets, change a schedule, or launch an agent.

## How the live process must be wired

1. Use a new, separately reviewed GitHub Actions workflow supporting `workflow_dispatch`. GitHub requires its file on the default branch. The expired readiness check is not a receiver, and the retired economic dispatcher's missing callee is not restored. Until separately authorized, do not alter the default branch.
2. Authenticate Neon with a dedicated repository-scoped credential authorized for Actions launches. Store the credential as a secret in the dedicated Neon function only after the final target is known. Do not reuse the token for posting wake comments. No arbitrary caller command, prompt, URL, workflow, ref, or provider.
3. Bind `GITHUB_ACTOR`, repository, event, and approved release ref at workflow intake; read the independently approved manifest from a pinned revision. Pass task ID and digest as data, never interpolate them into shell source. A successful admission check is not an execution receipt.
4. Atomically acquire a durable, unique claim before invoking one provider and record the attempt. If the attempt's outcome is unknown, reconcile instead of resending. Verify current included quota and no overage for the same account, model, and process. Record the actual GitHub run ID and worker result separately.
5. Until all checks exist, fail closed and do not activate the Neon launch schedule. No main changes, canonical writes, new database, paid calls, or new credential are made by this package.

[GitHub workflow_dispatch registration](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) · [GitHub dispatch credential](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)
