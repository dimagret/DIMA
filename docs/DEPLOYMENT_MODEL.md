# Deployment Model

TASK-001 does not deploy.

The output under `runtime/tenants/<tenant_id>` is a local configuration package
for inspection and future install workflows. It is not copied into live Hermes.

Future tenant deployments must keep client runtime data separate from Dmitry's
personal Hermes control plane.
