# FARM-31 delivery convergence

| Requirement | Verified result |
|---|---|
| Native supplied-answer entry | One real installed Codex worker under a disposable Diagram `clarify/clarification` run invoked the project-local skill and maintained helper once. |
| Bounded structured input | The helper checks one feature, Git HEAD, artifact digests, limits and exact selectors and treats replacement text as literal. The suite covers malformed and over-limit inputs. |
| Pre-write rejection | Stale Git and artifact state, duplicate, overlap and no-op fixtures passed with no publication calls and byte-for-byte preservation of all three files. |
| Recoverable publication | Tests passed for pre-publication failure, mid-write interruption, rollback, orphan staging cleanup, intervening edits and a change during staging. The command lock coordinates its own writers. |
| Observable result | The fixture independently matched the command's unified diff to all three files, including the literal supplied clarification history and marker-only checklist toggle. |
| Human gates | The disposable native handoff returned to Awaiting spec review with no approval and no active owner. FARM-31 waits for separate result and integration decisions. |

The approved spec and plan meaning are unchanged. The task checklist differs only in its nine completion markers. No remaining actionable gap was found in the approved route. Standalone delivery and installation were outside scope.
