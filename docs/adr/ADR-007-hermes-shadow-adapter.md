# ADR-007: Hermes Shadow Adapter

## Status

Accepted

## Decision

Presentation is separated from the TASK-004 reducer. The shadow adapter reads
the reducer workspace, creates an immutable owner preview snapshot, and maps one
explicit owner decision to one normalized TASK-004 event.

Decisions are bound to preview id, process revision, and source snapshot hash.
Callback options are dynamic data derived from current process state.

The adapter does not execute actions and is not coupled to direct messaging
APIs. TASK-005 provides skill source only; it does not install anything into a
live runtime.

Preview output is written atomically to prevent mixed snapshots.

## Consequences

Owner presentation can evolve without changing reducer behavior. Stale previews
are rejected before event generation. Operators can inspect preview artifacts and
decision events as deterministic sandbox files.
