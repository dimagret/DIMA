# ADR-006: Lead-to-Proposal Sandbox Process Engine

## Status

Accepted

## Context

The platform needs a deterministic sandbox process archetype for converting one
lead into a proposal without live Hermes, LLM calls, messaging, CRM, database, or
queue dependencies.

## Decision

Implement TASK-004 as a deterministic reducer that handles one external event
per CLI run. A workspace represents exactly one tenant/lead process instance.
The reducer may perform transient internal transitions such as `intake` and
`proposal_draft`, but persisted state remains in the documented state set.

Events are idempotent by canonical JSON SHA-256. Duplicate ids with identical
hashes are ignored byte-for-byte; duplicate ids with different hashes are
rejected.

Concurrent mutation is guarded by a non-blocking `fcntl.flock` lock outside the
workspace. Output snapshots are written as an atomic directory snapshot with a
sibling staging directory and backup restore path.

Proposal generation is behind a provider boundary. TASK-004 ships only
`DeterministicSandboxProvider`; no LLM is used.

## Consequences

The process is replayable, auditable, and safe for sandbox testing. Action plans
and approval requests are records only and do not perform external work.
