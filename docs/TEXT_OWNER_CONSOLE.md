# Text Owner Console

TASK-007A implements a text-only owner console for HermesOps shadow mode.

## Flow

Preview:

```text
/hermesops-shadow
tenant: demo-service
lead: lead-0001
operation: shadow-preview-only
```

The preview shows process status, brief completeness, proposal approval status, planned actions, risk flags, and option labels with opaque `option_id` values.

Selection:

```text
select <option_id>
```

Selection only reads `CALLBACK_OPTIONS.json` and the workspace, verifies the current snapshot, and returns a confirmation summary. It does not create an event and does not change the workspace.

Confirmation:

```text
confirm <confirmation_id>
```

Confirmation repeats the snapshot, revision, preview, option, and approval checks. Only then does it create a normalized sandbox event.

Apply:

```text
apply <event_id>
```

Apply is separate from confirmation and is the only step allowed to call process-run. Event paths must stay inside `runtime/shadow-events/`.

## Forbidden Inputs

Owner selection cannot provide `tenant_id`, `lead_id`, `event_type`, payload, paths, shell commands, or arbitrary JSON. Those values are derived from verified workspace state and selected callback option only.
