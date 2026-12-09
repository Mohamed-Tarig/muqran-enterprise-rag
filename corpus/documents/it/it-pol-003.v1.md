# Backup and Recovery Standard

Muqran Technologies — IT Infrastructure. Synthetic document for testing only.

Standard ID: IT-POL-003. Version 1.0. Effective 3 March 2026. Classification: Restricted (IT administrators).

## 1. Purpose

This standard defines backup frequency, retention and recovery objectives for Muqran systems, and the testing required to prove that recovery works.

## 2. System tiers and recovery objectives

Each production system is assigned a tier by its owner and the IT Infrastructure team.

| Tier | Examples | RPO | RTO |
|---|---|---|---|
| Tier 1 | ERP, HR portal, client delivery platforms | 15 minutes | 4 hours |
| Tier 2 | Email, document management, service desk | 4 hours | 24 hours |
| Tier 3 | Internal tools, test environments | 24 hours | 72 hours |

RPO (recovery point objective) is the maximum acceptable data loss. RTO (recovery time objective) is the maximum acceptable time to restore the service.

## 3. Backup schedule and retention

| Backup type | Frequency | Retention |
|---|---|---|
| Transaction log (Tier 1 databases) | Every 15 minutes | 7 days |
| Daily | Every night at 01:00 | 35 days |
| Monthly | First Sunday of the month | 12 months |
| Yearly | First Sunday of January | 7 years |

At least one copy of every daily backup is stored in the secondary data centre in Jeddah. Backups are encrypted with keys held in the hardware security module.

## 4. Restore testing

- Tier 1 systems: full restore test every quarter.
- Tier 2 systems: full restore test every six months.
- Tier 3 systems: sample restore test once a year.

Restore tests are recorded in the change management system, including the measured restore time compared with the RTO.

## 5. Responsibilities

The IT Infrastructure team operates backups and restore tests. System owners confirm tiers annually and approve restore test results. Backup failures must be investigated within 1 working day.
