# Tasks: FARM-31 bounded clarification command

## Validation setup

- [x] T001 Record the actual project-local `speckit-clarify` consumer path for the Diagram supplied-answer route and prepare an isolated repository/store fixture.
- [x] T002 Add focused failing contract and transaction tests at `tests/fixtures/clarification-command/`, including coverage for FR-001–006.

## Apply valid clarification changes (US1)

- [x] T003 Add the structured command under `.agents/skills/speckit-clarify/scripts/` with the bounded parser, feature/revision and target validation, and literal prose, request history and checklist operations.
- [x] T004 Implement exact candidate rendering and diff output, preserving unrelated bytes and the optional-checklist behavior.
- [x] T005 Wire the supplied-answer branch of the project-local `speckit-clarify` entry to invoke the command using bounded structured input. Preserve existing review, native handoff, and surrounding route behavior.

## Reject unsafe edits and recover interruptions (US2)

- [x] T006 Implement prepared publication with recoverable journal and lock, freshness rechecks, safe rollback and diagnostics.
- [x] T007 Exercise stale/duplicate/no-op validation, malformed/ambiguous/over-limit/escape inputs, no write attempts to any of the three artifacts, repeated application, injected write failures, interruption and preservation of intervening changes.

## Verify the ordinary workflow

- [x] T008 Run the disposable real Codex/Diagram supplied-answer case in [Quickstart](quickstart.md). Capture actual invocation, exact three-artifact diff and same-run review handoff with released ownership.
- [x] T009 Document the command bounds and recovery steps in the clarification skill and project guidance for the affected flow. Run the scoped checks and report their actual outcomes.

## Dependencies

T001 and T002 establish the entry and red tests. T003 and T004 provide validated application input and output. T006 must complete before T005 is considered functional. T007 verifies the transaction and rejection contract after T006. Finish T008 and T009 against the wired, checked candidate. No standalone rollout or production state change is necessary.
