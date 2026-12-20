# ENGIE CORE-FIRST — 2026-12-20 fixture regression follow-up

Read ENGIE.md, ENGIE-STATUS.md, ENGIE-HANDOFF.md, coordination-protocol.md, reservations-v7.json, ENGIE-DOT-NEXT.md and engie-dot.md on engie-chat-sync. DOT-REJOIN-01 verified and DOT-REJOIN-02 accepted; no duplicate signal.

Actual push run 50644746249, job 156272668885, failed after pytest execution: 4 failed, all FileNotFoundError for docs/chat-history/reservations-v7.json. The workflow had downloaded candidate and regression artifacts but had not checked out repository fixture. Artifact 17372984915 contains pytest output. This is not a demonstrated adapter defect; tests remain unaccepted.

Created new isolated workflow .github/workflows/engie-core-regression-20261220-fixture-fix.yml in engie/copilot-launch-mechanism, commit fcb79202e31250e78f077fc5f23083555e8c126a. It checks out engie-chat-sync read-only (persist-credentials false), then downloads pinned artifacts and runs pytest in venv. No model calls or secrets, no main/V7/canonical edits. Two immediate fetch_commit_workflow_runs(event=push) checks found no run; do not claim passing tests.

Next: check push run/jobs/logs/artifact for fcb79202; if pytest runs and fails, isolate true adapter defects for Copilot, and independently audit full files via Gemini only after verified free quota. Keep #62 production read/write/read gate closed. #61 scheduler remains unresolved. Table status 387/6230, independent 33 (documented, not freshly hashed).
