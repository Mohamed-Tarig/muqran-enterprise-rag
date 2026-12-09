# Incident Response Procedures

Muqran Technologies — Information Security. Synthetic document for testing only.

Procedure ID: IT-SOP-001. Version 1.0. Effective 1 April 2026. Classification: Internal (IT managers).

## 1. Purpose

This procedure describes how Muqran detects, classifies, contains and recovers from information security incidents, and who must be notified.

## 2. Severity levels

| Severity | Definition | Examples |
|---|---|---|
| Critical | Confirmed compromise of Restricted data or a Tier 1 system | Ransomware, confirmed personal data breach |
| High | Likely compromise or significant service impact | Compromised admin account, malware on a server |
| Medium | Contained compromise of a single user or device | Phishing with credentials entered, infected laptop |
| Low | Attempted attack with no impact | Blocked phishing campaign |

## 3. Response steps

### 3.1 Detection and triage

The Security Operations Centre (SOC) triages every reported or detected event within 15 minutes and assigns a severity.

### 3.2 Escalation and evidence

The incident lead assigns an incident identifier and records affected systems. Preserve evidence in restricted storage. Notify the security lead within 30 minutes of confirming a critical incident. Recovery requires documented approval from the incident lead.

### 3.3 Containment

Contain the incident by isolating affected devices, disabling compromised accounts and blocking malicious indicators. Do not power off affected servers unless the incident lead instructs you to, because memory evidence would be lost.

### 3.4 Notification

| Who | When |
|---|---|
| Chief Information Security Officer | Within 1 hour for Critical and High incidents |
| Data Protection Officer | Within 2 hours if personal data may be affected |
| Executive management | Within 4 hours for Critical incidents |
| Affected clients | As required by contract, after Legal approval |

The Data Protection Officer decides whether the incident must be reported to the regulator under the Personal Data Protection Policy (LEG-POL-001).

### 3.5 Recovery and closure

Systems are restored from known-good backups following the Backup and Recovery Standard. A post-incident review is held within 10 working days of closing every Critical or High incident.
