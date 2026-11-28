# Planning decisions

- Use the existing project-local Farmboy `speckit-clarify` consumer as the entry. The live launcher selects this skill for the native supplied-answer route, and the adapter documents the same ordinary entry. Wiring solely into preparation or a utility would leave the affected workflow untouched.
- Use a maintained Python command with a bounded declarative input. A generic patch preserves caller control but leaves clarification history, checkbox edits, multi-artifact validation and safe recovery to generated operations.
- Validate and stage all candidate content before publication. File-level replacement alone cannot cover an interrupted write across three paths. The worktree-local journal enables rollback and explicit recovery without adding a service or changing Diagram's ownership model.
- Reuse actual feature-directory selection and existing checkpoint and handoff helpers. Leave standalone clarification behavior out of this selected delivery and its validation scope.
