# Prepare a specification draft

`$farmboy-prepare-specification` selects a named/next-eligible roadmap feature, queries relevant context and saves a specification draft, quality findings and roadmap brief. Automation ends with **Needs clarification** or **Awaiting spec review**. It does not stay active waiting for human answers.

## Standalone and externally selected entry

Use `$farmboy-prepare-specification` for externally selected work in its caller-associated workspace, with selected identity/intent/segment and accessible Git constitution/direction/feature references. It drafts only that feature with the effective template and saves context-fit findings in existing notes; it does not reselect/activate a queue entry, allocate another directory or require a local roadmap brief/wiki. The endpoint remains Needs clarification or Awaiting spec review, before ordinary clarification and human approval.

Standalone entry retains the existing local selection/context, verified-ledger prerequisites, helpers/hooks and review stops described below. External entry is explicit caller selection, not a fourth selector or bridge. Existing Git constitution/direction/feature artifacts govern rules/context; accessible relevant references identify work/input revisions or current working state as needed. Ask for specific material stale/conflicting/missing input before dependent work, without invented answers, fixed packets or a provenance register. Core helper workspace/pointer/environment association must agree before effects; do not silently retarget it or add another activation.

See [workflow handoffs](workflow-handoffs.md) for all three examples, checkpoint/resume and coordinator-owned sequential ownership. No Diagram ownership service is needed for standalone use. A returned outcome is not handoff acceptance, approval, integration authority or permission for a next workflow. [Feature004 evidence](../specs/004-align-diagram-handoffs/validation/acceptance.md) distinguishes actual observations from pending cases. The existing001–003 evidence below remains attributable history, not a claim that it tested the004 external path.

## Use and prerequisites

Supply a supported Spec Kit project with its own rules, roadmap/wiki, effective spec template, feature setup/pointer helpers and installed roadmap-write/wiki-query/roadmap-brief capabilities. The only Farmboy runtime source is `.agents/skills/farmboy-prepare-specification/SKILL.md`; copy that directory into a supported project’s standard `.agents/skills/` location, preserving unrelated skills. There is no installer or additional configuration system.

Invoke ordinarily with “Use $farmboy-prepare-specification for feature 001.” To validate native Goals, the objective must end at drafting/handoff, for example:

```text
/goal Use $farmboy-prepare-specification for the selected test feature. Save a usable specification draft, actual quality/fit findings and an explicit Needs clarification or Awaiting spec review handoff. Finish this Goal at that handoff, before clarification answers or human approval. Do not plan, approve or implement.
```

This is an objective example, not proof that the installed host can complete it. Existing specify may ask questions before finishing, so this drafting skill uses resolved templates/setup rather than invoking the full interactive command and bypassing its requirements. Missing supported capability or a governing conflict is a blocker.

## Clarify, review and plan

At **Needs clarification**, separately invoke existing `$speckit-clarify` ordinarily after the preparation Goal is complete. It asks actual questions and genuinely waits; supported focused rounds preserve command/platform limits. No additional Farmboy clarification skill is needed. After clarification, reconcile affected findings/brief through existing capabilities and present **Awaiting spec review**. Review can return to clarification. The human chooses review depth; explicit approval is still prerequisite for **Ready for planning**. No planning follows by inference or from this preparation invocation.

Handoff labels use existing spec notes, not a new schema or Diagram state store. Resume revalidates target/current artifacts and the correct stage without duplicate activation or resurrecting a completed Goal to wait for input. Manual template-based drafting and ordinary core clarification remain available.

## Verification status

Independent disposable-project observations demonstrate the revised ambiguous and settled handoffs, native Goal completion observed by the operator and corroborated by session history, ordinary core clarification with a real question/answer/review stop, and explicit test-only approval recognition without planning. The settled revised case revalidates an existing draft; earlier recorded tests cover named/eligible creation, negative selection and changed-artifact/input resume. That historical test API did not expose a native Goal-state receipt; current sessions must inspect only their actually exposed supported controls and verify readback. The earlier combined Goal design stalled at unanswered input and remains a historical failure; automatic suspension/resumption across human waits is not supported by this delivery claim.

After ordinary clarification changes a draft, separately use `$speckit-flow-roadmap-brief` with its exact feature target to refresh any stale fit evidence before relying on it for current human review. Core clarify can disclose that manual next step; no additional hook or clarification skill is required.

See [actual evidence and limits](../specs/001-prepare-specification/validation/acceptance.md) for runtime versions, source hashes and final checks. This first workflow does not establish acceptance of the later planning/delivery workflows or the full three-segment Farmboy lifecycle.

### Applying answers already supplied through Diagram

For an admitted supplied-answer clarification, the project-local skill invokes the maintained command from the selected workspace. The worker writes the requested prose and checkbox choices into a versioned JSON file, along with the original answers and provenance. The command verifies the complete set, then applies it and returns a unified diff.

```sh
python3 .agents/skills/speckit-clarify/scripts/apply-clarification.py apply --feature-dir specs/001-example --input /path/to/change-set.json
python3 .agents/skills/speckit-clarify/scripts/apply-clarification.py recover --feature-dir specs/001-example
```

The [clarification skill](../.agents/skills/speckit-clarify/SKILL.md) documents the JSON fields and the 64 KiB and 32-operation limits. Exit 1 rejects an invalid input. Exit 2 requires inspection before retrying. Recovery can roll back an interrupted application when it can verify the recorded file states. It preserves and reports unexpected intervening work. The worker still checks the meaning of the diff, and the existing independent review and Diagram handoff follow the application.

The command lock serializes its own writers. Freshness is checked again immediately before each replacement. Other tools do not participate in that lock, so avoid concurrent edits to the selected artifacts during apply or recovery.
