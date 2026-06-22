# ADR-001: Platform Core

## Status

Accepted for TASK-001.

## Decision

Build the first slice as a local Python standard-library CLI that validates JSON
inputs and writes deterministic tenant configuration packages.

## Consequences

- Simple local verification.
- No runtime coupling.
- No production dependency footprint.
