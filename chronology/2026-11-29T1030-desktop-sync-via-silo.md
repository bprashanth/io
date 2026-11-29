# 2026-11-29 10:30: the desktop syncs through silo, the same way Signal does

Follows [2026-11-28T2155](2026-11-28T2155-pairing-live.md). Silo side: branch `signal-desktop` d8040a5,
`chronology/2026-11-29T1030-setup-page-real-sync.md`, `docs/gateway.md`, `docs/sandboxes.md`.

- **What lives where.** Silo has the setup page, Google sign-in, the sync (one function for the setup page, Signal's
  `sync` and `POST /v1/sync`) and the containers. io's desktop only asks: `desktop/idli sync`, when paired, is
  `POST /v1/sync` plus polling `GET /v1/sync` (`desktop/core.py` `remote_sync`). Unpaired, a local sync is
  user-managed, as before.
- **Router:** `/v1/sync` to silo's API (18771); `/setup/*` and `/oauth/google/callback` to silo's setup page (18770).
  Cloudflare Access: an email allow-list on `/setup` and `/oauth`, the service token on the rest.
- **Lock:** `desktop/core.lock` pins silo d8040a5, core 0.6.1, contract 1 (push silo first).
- **Checked:** desktop tests `tests/test_core_remote.py` and `tests/test_core_import.py` (11 passed, including the
  new `test_sync_when_paired_uses_the_servers_sync`); router tests (11 OK); from the paired DGX, `desktop/idli sync`
  got silo's "Connect Google on the setup page first."
