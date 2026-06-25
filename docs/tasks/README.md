# Task Contract Archive

Task contract lifecycle:

1. Root `TASK.md` contains only the current active task.
2. After a task is completed, its final contract is copied to
   `docs/tasks/TASK-NNN.md`.
3. Historical regression tests read only the archived task file.
4. Historical task files are immutable after completion.
5. A new task must not break regression tests for previous tasks.

Archived tasks:

- `TASK-003.md`
- `TASK-004.md`
- `TASK-006.md`
- `TASK-007A.md`
- `TASK-008.md`
