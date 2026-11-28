# FARM-31 delivery

The project-local Farmboy `speckit-clarify` skill invokes `apply-clarification.py apply --feature-dir specs/<feature> --input <change-set.json>` after native admission of supplied answers. The command validates the bounded change set and publishes the spec, request history and checklist edits with a recoverable journal. Independent review and the ordinary native handoff follow the command.

## Verification

- Native focused invocation `2e39adb3c1b0402d99503368f5c300f4` passed 15 tests. The [applicability assessment](validation/check-applicability.json) retains the earlier test invocation and explains why the revised candidate uses the latest one.
- The [disposable native validation](validation/diagram-clarification.json) records the installed Codex command event, before/after digests, exact diff digest, independent fixture review and released native handoff. The run reused two genuine recorded answers. For example, the unresolved placement timing was replaced with once-only atomic placement of all configured pawns in Geneva after Player Deck setup and before Enter Play. The request history gained the supplied answers and the checklist marker changed from `[ ]` to `[x]`.
- The first disposable run stopped before any artifact write when approval review denied writing the fixture input with a personally named provenance string. That run was released without a completed handoff. A new disposable replay retained the exact answers and used a name-free archive reference as provenance.
- The [independent plan review](validation/plan-review.md) had no required or optional findings. The [delivery convergence](convergence.md) checks the saved implementation and recorded test evidence against the approved requirements. The optional unrelated wiki-ingest hook was omitted.

The standalone route, shared poller, actual Ludo feature and installed copies were outside the delivery. This local candidate awaits separate human review.
