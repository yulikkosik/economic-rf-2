# Dispatcher offline contracts — not installed

Run from this directory with `python -m unittest -v`. Two suites, 25 cases.

- #62: Only an independently verified receipt binding repository, ref, expected parent, exact candidate commit, payload digest and operation identity may resolve an ambiguous write. Exact current head or proven ancestry establishes applied. Explicit nonacceptance plus a verified unchanged head requires fresh admission; never an automatic retry. Equal old head without explicit rejection remains unknown.
- #61: Draft reference envelope `approved: [{path, sha256}]` binds a reviewed passport to exact snapshot bytes. Validate unique reference paths and passport IDs, content digest, and review fields. This describes reference-level review only, not methodology, evidence authenticity, or dispatch authorization. The path prefix is deliberately restricted in the fixture, and still needs compatibility confirmation against real approved records.
- Neither fixture implements an authenticated reader, lease store, scheduler, or write transport. Nothing calls GitHub, Neon, or a model. No workflows, secrets, data files, or runtime code were changed.
