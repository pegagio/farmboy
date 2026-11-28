# Feature Specification: Apply specification clarifications with a bounded command

**Feature Branch**: `031-clarification-command`
**Created**: 2026-11-28
**Status**: Draft for human spec review
**Input**: [FARM-31 request](request.md)

## User Scenarios & Testing

### User Story 1 - Apply supplied answers as one reviewable change (P1)

After the operator supplies clarification answers, the Farmboy worker decides how those answers affect the specification and checklist. It gives a maintained command a structured description of the intended changes. The command applies the specified changes and returns a diff that the reviewer can compare against the answers.

**Independent test**: Run the ordinary supplied-answer workflow on a feature with a specification and checklist. Have the worker provide a prose replacement, a clarification record entry and a checklist toggle. Check all three changes in the returned diff and inspect the unchanged review and handoff boundary.

1. **Given** the current feature revision and unambiguous expected targets, **when** the command receives a valid change set, **then** each requested edit appears once and unrelated content is preserved.
2. **Given** that the existing workflow has no applicable checklist change, **when** a valid change set omits checklist operations, **then** the command leaves the checklist untouched.
3. **Given** replacement prose containing punctuation, shell syntax or code examples, **when** the command applies the change set, **then** it treats the prose as literal text.

### User Story 2 - Reject unsafe edits and recover interrupted application (P1)

The worker needs actionable failures and can safely correct a stale or malformed change set without manually finding and undoing partial edits.

**Independent test**: Submit a change set with a valid first edit and an invalid last edit. Then simulate interruption during a separate valid multi-file application and verify the documented recovery outcome against the selected revision.

1. **Given** a stale revision or missing, ambiguous, stale, duplicate, overlapping, no-op, out-of-scope or over-limit operation, **when** the worker submits the set, **then** the command rejects it before modifying any selected artifact and identifies the failed validation.
2. **Given** that a selected target changes between validation and publication, **when** the command detects the conflict, **then** it preserves the intervening change and returns a conflict or a recovery-required result as applicable.
3. **Given** an interrupted multi-file write, **when** the next supported recovery step runs, **then** it identifies the interrupted application and either restores the original artifacts or completes the exact validated set. It refuses to overwrite unexpected intervening changes. A partial application cannot be reported as successful or handed off for review.

## Requirements

### Functional Requirements

- **FR-001**: Farmboy MUST provide a maintained, deterministic command for the ordinary supplied-answer clarification workflow and use it to apply routine edits without worker-generated editing scripts. The worker retains responsibility for interpreting answers, drafting any replacement prose, selecting affected text and deciding checklist changes.
- **FR-002**: The command MUST accept a bounded structured change set for one selected feature, against its expected revision, with explicit expected and replacement text for a uniquely identified specification target, or a uniquely identified insertion point. The request may also explicitly record the selected supplied question and answer at the workflow's existing clarification record location and toggle named checklist items from their expected state. The command MUST restrict edits to the feature's existing supported artifacts and operation types. It MUST treat all submitted prose as data.
- **FR-003**: Before the first artifact write the command MUST validate revision and target freshness, feature containment, operation shape, operation count and payload size. It MUST reject absent, ambiguous, conflicting, duplicate or unchanged targets, including an already-recorded clarification or a checkbox already in the requested state. Limits MUST be documented and violations MUST identify the rejected limit.
- **FR-004**: The command MUST validate and prepare the entire set before writing. Applying a valid set MUST either publish all selected changes together or provide an explicit, safe recovery path for an interrupted publication. It MUST preserve unrelated files and content, protect intervening edits, and never treat an uncertain or partial application as successful. A resubmission after a successful application MUST fail safely without repeating an edit.
- **FR-005**: The command MUST return a reviewable diff of the exact applied edits on success and actionable failure information otherwise. Checklist operations MUST change only the selected checkbox markers. The clarification record MUST retain the supplied question and answer and their existing provenance association.
- **FR-006**: Existing independent review and Diagram native handoff MUST retain their current roles, inputs and authority. An applied change set supplies review evidence but conveys no approval or ownership change. The reviewer MUST remain able to assess that the authored edits faithfully reflect the supplied answers and preserve unaffected requirements.

### Key Entities

- **Change set** — One expected feature revision and a bounded collection of explicit edit operations containing literal text and expected targets.
- **Clarification record** — The selected supplied question and answer and their existing provenance association.
- **Application result** — A reviewable diff on success, a validation or conflict diagnostic, or an explicit recovery-required outcome.

## Success Criteria

- **SC-001**: A representative normal supplied-answer workflow applies the three supported kinds of edit through the maintained command. Its diff matches the supplied change set and the workflow proceeds to its usual independent review and native handoff.
- **SC-002**: Stale, ambiguous, duplicate, overlapping, no-op, out-of-scope, malformed and over-limit fixtures all fail before any selected artifact changes.
- **SC-003**: An interrupted publication test shows that the original or complete validated result can be recovered, that intervening edits are protected, and that no partial result reaches review.
- **SC-004**: A repeat of an already applied change set leaves the resulting bytes unchanged and does not create a second clarification record.

## Scope and Fit

FARM-1 owns the surrounding specification workflow. FARM-31 changes the routine application step after clarification answers are supplied and preserves the existing review, handoff, and approval boundaries. The design of the input format, concrete bounds, and publication mechanism belongs to planning. The selected feature does not require a general editor, language interpretation by the command, a model budget, a watchdog, or a DIAG-40 behavior change.
