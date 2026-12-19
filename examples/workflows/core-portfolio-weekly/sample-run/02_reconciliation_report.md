# Broker / trader-memory reconciliation

Status: MATCH
Manual allocation review may continue: true

As of: 2026-06-27T16:00:00+00:00
Account alias: fictional_core

| Symbol | Broker shares | Memory shares | Broker / memory direction | Status |
| --- | --- | --- | --- | --- |
| FICTA | 300 | 300 | LONG / LONG | MATCH |
| FICTB | 400 | 400 | LONG / LONG | MATCH |
| FICTC | 600 | 600 | LONG / LONG | MATCH |

- Completeness, account attribution and live freshness are operator assertions.
- can_continue permits manual allocation review only; it never authorizes orders.
