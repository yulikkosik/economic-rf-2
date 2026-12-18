# DOT-CORE-LAUNCH-04: isolated two-input launcher

Workflow: `.github/workflows/dot-core-launch-04.yml`. The only automatic event is a push updating that file on `dot/core-launch-04`; there is no schedule. Both paths call `launch.py`, with one owner identity gate, one fixed plan and one V7-backed local queue. Non-pilot refs/repos, bots, mismatched owners and changed fixtures are rejected before queue initialization. On a shared queue path, simultaneous and repeated submissions have one V7 reservation and one deterministic receipt. The dispatcher is synthetic and returns 42; it cannot access economic sources, write production data, launch other workflows or access model credentials. The workflow's own token is read-only.

The job uses a pinned existing runtime and migration patch and asserts that the input V7 blob, history and previous plans stay intact. Unit tests feed representative manual and push metadata into the same function; the actual automatic push runs the CLI with GitHub's event metadata. A GitHub rerun starts a fresh disposable queue, not a persistent cross-run queue. Workflow concurrency serializes this pilot, but is not a production deduplication guarantee. #62 must supply and verify one durable authorized backend before use for real runs; #65 is a separate executor effort. Stop before any production V7 upgrade.

## Manual launch on a phone

The pilot file exists only on its isolated branch. GitHub requires a workflow with `workflow_dispatch` on the default branch for the native manual Run workflow button. Nothing was installed there. After a separately authorized registration: open the repository in a mobile browser (use Desktop site if Actions is hidden), then Actions → Dot core launch isolated pilot → Run workflow → branch `dot/core-launch-04` → Run workflow. Check event `workflow_dispatch` and the verify job. These steps are not available to start this branch-only test today.

[Trigger requirements](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch).
