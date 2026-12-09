# VPN Access Guide

Muqran Technologies — IT Service Desk. Synthetic document for testing only.

Guide ID: IT-GDE-001. Last updated 10 February 2026.

## Overview

MuqranConnect is the company VPN. You need it to reach internal systems, such as the ERP, file shares and the intranet, when you are outside a Muqran office. Email, Teams and the HR portal work without the VPN.

## Requirements

- A company-managed laptop. Personal devices cannot connect.
- An active Muqran account with multi-factor authentication registered.
- The MuqranConnect client, preinstalled on all company laptops. If it is missing, install it from the Company Portal.

## Connecting

1. Open MuqranConnect from the system tray.
2. Enter the gateway address `vpn.muqran.example` if it is not already filled in.
3. Sign in with your Muqran email and password.
4. Approve the push notification in the authenticator app.
5. Wait until the status shows "Connected". The first connection may take up to 1 minute while the device health check runs.

## Rules

- Split tunnelling is disabled: all traffic goes through the VPN while you are connected.
- Sessions disconnect after 12 hours and after 30 minutes of inactivity.
- Do not connect from countries where the company does not operate without prior approval from Information Security.

## Troubleshooting

| Error code | Meaning | What to do |
|---|---|---|
| E-401 | Password expired or incorrect | Reset your password (see IT-KB-001) and try again |
| E-403 | Device not compliant | Restart the laptop and install pending updates from the Company Portal |
| E-408 | MFA request timed out | Reconnect and approve the request within 60 seconds |
| E-503 | Gateway unavailable | Wait 5 minutes and retry; if it persists, call the Service Desk |

If the problem continues, contact the IT Service Desk on extension 1234 and mention the error code.
