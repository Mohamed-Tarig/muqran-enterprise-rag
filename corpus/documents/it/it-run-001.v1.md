# Production Incident Runbook

Muqran Technologies — IT Operations. Synthetic document for testing only.

Runbook ID: IT-RUN-001. Last updated 5 May 2026. Classification: Restricted (IT administrators).

## Scope

Operational steps for on-call engineers responding to incidents on the client delivery platform. Use together with the Incident Response Procedures (IT-SOP-001).

## On-call

The on-call rota is published in the operations calendar. The primary on-call engineer must acknowledge a page within 10 minutes; if not, the page escalates to the secondary engineer and then to the Head of IT Operations.

## Platform health checks

Check the load balancer and application nodes first:

```bash
ssh ops-bastion.muqran.internal
curl -s https://lb01.muqran.internal/healthz
kubectl get pods -n delivery --field-selector=status.phase!=Running
```

A healthy platform returns `ok` from `/healthz` and no pods outside the `Running` phase.

## Common incidents

### Database connection exhaustion

Symptoms: API errors with "too many connections" and rising latency.

1. Check active connections on the primary database `pgdb01.muqran.internal`.
2. Restart the API deployment with `kubectl rollout restart deployment/api -n delivery`.
3. If connections stay above 90% of the limit, page the database administrator.

### Certificate expiry

Certificates are renewed automatically 30 days before expiry. If a certificate has expired, renew it manually through the certificate manager and record the incident.

### Disk space on log servers

Log servers `log01` and `log02` alert at 80% disk usage. Archive logs older than 14 days to cold storage; never delete security logs.

## Break-glass access

Break-glass administrator credentials are stored in the vault under `ops/breakglass`. Using them requires approval from the Head of IT Operations, and every use is reviewed by Information Security within 1 working day.
