# 2026-11-29: pairing shows silo's /pair wording

Branch `signal_tui_cli`. Silo's Signal commands now start with `/` and `/help` lists them (silo chronology
`2026-11-29T*-slash-commands.md`).

- `desktop/desktop/core.py pair` prints the server's own `say` ("Send /pair 482913 to Idli on Signal."), falling
  back to the same wording for older servers. The client no longer words Signal commands itself.
- `desktop/core.lock` pins silo f5764e2 (core 0.6.1, contract 1).
- Checked: the live API's `/v1/pair/start` on the DGX says "Send /pair …"; `tests.test_core_remote` and
  `tests.test_core_import` OK.
