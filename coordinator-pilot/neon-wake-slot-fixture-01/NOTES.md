# Neon item 4: isolated ENGIE-WAKE deduplication candidate
No sending, deploying, live data change, GitHub write at runtime, or rate-limit bypass.
This is an offline candidate plus evidence, not the source of the active Neon deployment.

| # | Review unit | Result |
|---|---|---|
| 1 | Identify prior candidate | ae50449e adds clock fixtures, not a deployed handler |
| 2 | Identify active deployment | engiewake63 deployment 2 metadata exposes no source package |
| 3 | Enforce authenticated trigger scope | Candidate tests check exact trigger, trusted ingress, project/branch/function/path, and known schedule |
| 4 | Distinguish confirmed send and ambiguity | An exact created comment may confirm; timeout or unmatched 201 remains held |
| 5 | Incomplete vs complete searches | Both block unsafe resending; only full pagination can establish absence |
| 6 | Overlap/replay | One of eight concurrent fixture claims wins; replay does not produce a second effect |
| 7 | Canonical schedule time | Accept UTC seconds-only or .000Z at exact 10-minute boundary; never round arrival in the live adapter |
| 8 | Marker separation | Exact whole-body ENGIE marker only; DOT signal cannot suppress ENGIE |
| 9 | Retry window | Confirmed keys survive more than 432 newer entries; unresolved claims are not purged |
| 10 | Observed incident replay | 23:50 and 00:10 Kyiv were distinct scheduled slots. Both elapsed-time and cross-marker explanations fit logs; deployed cause unproved |

Local commands from this directory after checking out the pinned branch:
`node test_neon_slot_adapter.mjs`, `python -B replay_observed.py`,
`python -B reconcile/test_phase.py`, `python -B reconcile/test_ledger_fixture.py`.

Operational gate: independently capture exact active source and a rollback
artifact, confirm Neon's documented trigger boundary and runtime route, bind
a least-privilege transactional ledger, explicitly confirm admission policy
separate from deduplication, and review output before enabling any sends.
The SQLite prototype is not a Neon DB migration. Retain durable keys for the
provider retry horizon plus margin and never purge unknown outcomes merely due to age.
Verify actual Engie start independently of GitHub comment delivery.
