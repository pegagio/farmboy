# Apply specification clarifications with a bounded command

**Feature:** FARM-31

## Intent

Replace generated editing scripts in Farmboy's supplied-answer clarification workflow with a maintained command that validates a bounded structured change set before editing the selected feature. Worker-authored prose is data. Keep independent review and Diagram's native handoff unchanged.

## Example

Given a pinned specification revision, apply explicit prose replacements, record the supplied clarification, and toggle named checklist items. Reject stale targets, duplicate operations and no-op edits before any write. Apply valid edits all-or-nothing or with explicit recovery and produce a reviewable diff.

## Selected workflow

Prepare and independently review the specification, then wait for human specification approval.
