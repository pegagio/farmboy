# Farmboy quick reference: spec to integration

Use this when **you pick the feature and drive each stage in Codex**, without Diagram or a poller. Say “externally selected” in the prompt: it means you already picked the feature and its workspace. You don't need a Farmboy roadmap or wiki to use this route. This guide is for projects configured to use Farmboy directly; it doesn't change the workflow of a Diagram-managed project.

The `$...` names below are **Codex skills**, not shell commands. Run the Git and Bash examples in a terminal, or ask Codex to run them. Replace the example feature, branch, paths, and commit placeholders with your own.

| Stage | What to invoke | Where to stop |
| --- | --- | --- |
| Specification | `$farmboy-prepare-specification` | Clarification or spec review |
| Clarification, if needed | `$speckit-clarify` | Human approval of the finished spec |
| Planning | `$farmboy-prepare-implementation-plan` | Full proposal ready for review |
| Independent plan review | `$farmboy-request-plan-review` | Review findings and human plan approval |
| Delivery | `$farmboy-deliver-approved-plan` | Tested local commit ready for result review |
| Integration | Git, following your project's branch policy | Accepted commit integrated and checked; no implicit push |

## 0. Select the feature and open its worktree

Open Codex in the **consumer project's feature worktree**, with Farmboy and the project's Spec Kit skills available there. For existing work, reuse its branch and spec directory. Check that `.specify/feature.json` points to that directory and that any `SPECIFY_FEATURE_DIRECTORY` override agrees. Don't rerun scaffolding for a feature that already exists.

For a new feature, here's an example from the project root. Use your project's integration branch in place of `develop` if it differs.

```bash
git worktree add -b feature/drive-ferry ../game-drive-ferry develop
cd ../game-drive-ferry
bash .specify/scripts/bash/create-new-feature.sh --json \
  --short-name drive-ferry "Add Drive/Ferry movement"
```

The second command sequence uses the installed project helper to create the spec directory and update the pointer; it doesn't create the Git branch. Use the actual `SPEC_FILE` it prints. If your project uses a different scaffolding helper, follow that project's instructions.

## 1. Draft and approve the specification

```text
Use $farmboy-prepare-specification for externally selected Drive/Ferry
in this worktree at specs/<feature-dir>. Use the project constitution and
this brief: the active player can spend one action to move to an adjacent
city. A rejected move changes nothing. Leave role powers out of scope.
Save the spec, flag open product decisions, and stop for review. No Diagram.
```

If the handoff says **Needs clarification**, resolve it in a separate turn:

```text
Use $speckit-clarify on specs/<feature-dir>/spec.md. Ask only questions
that affect behavior or scope, one at a time. Record my answers in the
spec and stop for spec review. Don't start planning.
```

Review the behavior and scope. Approve the exact spec you're happy with, for example: “I approve `specs/<feature-dir>/spec.md` at `<spec-commit>`.” Use a feature-scoped Git checkpoint if needed to make the approved version unambiguous.

## 2. Prepare the implementation plan

```text
I approve the spec at <spec-commit>. Use $farmboy-prepare-implementation-plan
for externally selected Drive/Ferry in this worktree. Prepare the plan,
tasks, and design artifacts. Run the consistency analysis and resolve
in-scope defects. Summarize what changes, how you'll verify it, and what
stays unchanged. Stop for full-plan review. No Diagram or implementation.
```

Checkpoint the complete proposal in Git before sending it to independent review. Record the proposal commit separately from the spec approval. Use ordinary scoped commits and project hooks; don't include unrelated edits.

## 3. Get an independent plan review and approve the plan

```text
Use $farmboy-request-plan-review to arrange one independent quality review
of Drive/Ferry at proposal <proposal-commit>, based on approved spec
<spec-commit>. The reviewer may assess and report, not edit the proposal
or approve it on my behalf. Return the saved report and any required
corrections. Stop for my decision. No Diagram.
```

The request skill arranges one independent review if session tooling is available. If you're opening the independent session yourself, have a session that didn't author the plan run `$farmboy-review-implementation-plan` with the same exact proposal, approved spec, workspace, and bounded review instructions.

The reviewer saves `specs/<feature-dir>/validation/plan-review.md` and returns its path and SHA-256. For direct use, verify the report bytes match that digest and save the report in a **separate, scoped Git commit** if it isn't already committed. Keep the **reviewed proposal commit** and the **report path and commit** together; don't substitute the report commit for the proposal commit.

Fix required findings before approval and review the revised proposal again. If the fix changes the approved behavior, return to spec review as well. A quality pass is not your plan approval.

## 4. Approve the exact plan and deliver

```text
I approve Drive/Ferry's proposal at <proposal-commit>, based on spec
<spec-commit> and validation/plan-review.md at <report-commit> in the
feature directory. Use $farmboy-deliver-approved-plan for this externally
selected feature. Implement it, run the project's required checks, and
save a scoped local delivery commit. Return the exact commit, actual check
results, and a short way to try the new behavior. Stop for result review.
Do not use Diagram, merge, or push.
```

For example, on Ludo the project check is `mise run check`. Ask for a demonstration through the public interface when practical. If delivery can't finish or a required check fails, get the exact blocker and remaining work; don't treat a partial result as ready to integrate.

## 5. Accept the result and integrate separately

```text
I accept delivery <delivery-commit> for Drive/Ferry. Integrate that exact
commit into develop using the project's Git policy. Verify the result is
on develop, rerun the required checks there, and report the resulting
commit. Stop if the target has diverged or the tree is dirty. Do not push.
```

If the project permits a fast-forward, run this in the clean checkout of the integration branch (not in the feature worktree):

```bash
git status --short --branch
git merge --ff-only <delivery-commit>
git merge-base --is-ancestor <delivery-commit> HEAD
git rev-parse HEAD
```

Stop before the merge if you're on the wrong branch or the tree isn't clean. If fast-forwarding fails, inspect the divergence and follow the project's policy rather than silently rebasing or merging a different candidate. Run the project checks after integration. Push is a separate decision.

## Resuming in a new session

Give Codex the worktree, feature directory, exact saved commits, applicable approvals, and the **one stage** you want next. Skip stages already completed for unchanged artifacts. A material change goes back to the affected review.

For more detail, see [workflow handoffs](workflow-handoffs.md), [independent plan review](review-implementation-plan.md), and [delivery](deliver-approved-plan.md).
