# Delivery validation

## Real Diagram-coordinated supplied-answer run

1. In a disposable Git checkout and Diagram store, select the delivered Farmboy local clarification skill and its helper under the ordinary consumer resolution. Establish an isolated, released `Needs clarification` checkpoint containing `spec.md`, `request.md` and a requirements checklist. A fixture could ask whether an export includes headers, with the content and checklist initially unresolved.
2. Have a human actually answer the fixture question through the normal supplied-answer entry. For example, the operator may choose “Include the header row in every export.” Record the real answer and provenance via the native selected revision route and admit exactly one ordinary `clarify/clarification` run. Run the real Codex/Farmboy consumer with the entry that Diagram selects, preserving its native ownership and review gates. Fixture data and human answers have no authority in production.
3. Record evidence from that session that `speckit-clarify` invoked the maintained executable with the structured request. Confirm its output diff shows the intended spec requirement, the literal answer and provenance in request clarification history, and the expected checkbox toggle. Compare the diff with before/after bytes and confirm no unrelated changes.
4. Read back the independently checked committed artifacts and the same draft's accepted Diagram handoff at `Awaiting spec review`, including released ownership. Record the exact handoff and commit. Keep human spec approval pending.

## Rejection and failure checks

- For stale, duplicate and no-op requests, include an earlier otherwise valid edit and independently snapshot all three artifacts. Compare before and after bytes for all three and instrument the publication boundary to assert no artifact write was attempted. Exercise duplicate operations, replay and unchanged checkbox input explicitly.
- Test malformed and over-limit input, missing/ambiguous targets, overlap, traversal or symlink escapes, literal shell-like prose and unchanged optional checklist behavior.
- Inject a write failure before publication and after the first published file. Inject interruption between files. Verify the reported result and recovery at each boundary, with no success handoff while the set is incomplete. Verify recovery restores original bytes when safe, refuses unexpected intervening content without clobbering it, and succeeds or returns an actionable state on reinspection.
