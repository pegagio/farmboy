# Implementation Plan: Apply specification clarifications with a bounded command

**Feature** FARM-31
**Branch** `031-clarification-command`
**Approved input** [Specification](spec.md), commit `735abc9`
**Status** Proposal for independent quality review and then human plan approval

## Approach

Add a small Python command to the project-owned Farmboy clarification skill at `.agents/skills/speckit-clarify/scripts/apply-clarification.py`. Use the standard library and existing local feature resolution and path checks where they have the required semantics. The command accepts a size-limited JSON change set and emits a diff or a diagnostic. It neither resolves clarification questions nor calls Diagram. Keep the feature boundary anchored to the active worktree and the selected specification directory.

### Actual entry point

Diagram admits the `clarify/clarification` segment for supplied answers. Its launcher explicitly selects `speckit-clarify` and provides the supplied answers and provenance. The Farmboy Diagram adapter maps ordinary clarification to the same skill and retains native ownership and handoff duties. Wire the command into the **project-local Farmboy `.agents/skills/speckit-clarify/SKILL.md`** answer-application steps for this admitted supplied-answer path. Resolve and verify the loaded project-local skill in the disposable consumer. An initial drafting run, an invocation of the CLI by the test harness alone, or a path that never reaches native handoff cannot establish this behavior. Preserve existing skill resolution, draft flow, standalone behavior and other consumers. If the project-local skill is shadowed, resolve the existing project-local selection mechanism before claiming coverage. No Diagram source edit or deployment is planned.

### Validation and publication

Use the [command contract](contracts/clarification-command.md). Check the source revision, the three selected artifact states (including expected absence of an optional file), containment, limits, targets and all operations before writing any selected artifact. Render candidates in memory. Keep a small journal in the isolated worktree's Git metadata with original and intended bytes and the file identities/digests needed for recovery. Use an exclusive worktree transaction lock and same-filesystem replacement for each changed file. Recheck before publication and before any recovery write. Restore known partial writes only when the entire affected set still matches recorded original or candidate state. Leave unexpected state untouched and return recovery-required when safe recovery is blocked. See [Data model](data-model.md).

Once the command completes successfully, the existing worker reconciles the diff against the genuine answers. Independent review checks the actual committed artifacts. The adapter records the ordinary spec review or further-questions handoff only after successful application and existing checks. Preserve supplied-answer provenance in the existing record convention. Failures must remain visible and cannot produce a successful handoff.

## Validation and handoff

Run focused command tests, interruption and drift fixtures, and a real Codex session in the disposable Diagram-coordinated consumer described in [Quickstart](quickstart.md). Verify the command invocation by process or tool-call evidence plus the exact returned diff and committed artifact bytes. Record native readback for the same run, including released ownership, and evidence for rejection before any write to all three artifacts. Tests use disposable state and do not touch the shared poller, production database, existing projects, or real approval records. Preserve existing independent review and handoff checks as separate from command diagnostics.

## Constitution check

- Spec evolution stays within this feature and uses the reviewed draft as fixed planning input.
- The selected planning segment produces artifacts, fresh analysis and a quality proposal. Human plan approval remains separate.
- The reusable command replaces fragile repeated mechanic work. The transaction journal covers a specific interrupted publication failure within the Git worktree, with no second coordination store.
- Delivery must exercise the ordinary affected workflow in a real Codex session and verify its stopping point. Implementation, deployment and further approval are outside this checkpoint.
