# 2026-11-28: the core is silo; the Paseo app is a client in `desktop/`

## What the owner wanted
- **The core is silo:**
  - the `idli` command;
  - its two built-in interfaces, Signal and the terminal (TUI);
  - the models it relies on.
- **Everything else is a client:** Paseo, delegating to Claude Code, and redaction layers.
- **A simple way for a client to import the core.**
- **The latest Paseo setup moved to `desktop/`:** self-contained, installable on a machine with Claude Code, and
  working with a known version of the core.
- Commit, declaude and test. Update the chronology and narrative, and write a doc on using the core.

## What was done
- **Silo** (branch `core-version`, commit `d65db83`, not pushed):
  - `idli version [-o json]` reports `{"core": "0.6.0", "contract": 1, "commit"}` and needs no store or network;
  - `core/VERSION`;
  - `CONTRACT` in `core/lib/idlicli.py`, with a rule for when to bump it;
  - `core/tests/test_version.py`;
  - `docs/clients.md`: core vs client, the contract, the pinned-checkout import, and what the core does not do;
  - a pointer from `docs/cli.agent.md`.
- **io:**
  - `git mv benchmarks/runs/2026-11-06-oss-desktop-independent/cowork desktop`. The old path is now a tracked symlink
    to `desktop/`. The untracked `.venv`, which has absolute paths, the two live form servers and the DGX Paseo
    workspaces all keep working through it.
  - The private model's settings template moved from `laptop/` to `desktop/desktop/`.
  - `paseo/ui/README.md` became `desktop/PASEO_UI.md`, and a "Moved" pointer was left behind.
  - **The import:**
    - `desktop/core.lock` pins silo `d65db832c3a8` and contract 1;
    - `desktop/desktop/core.py` (`fetch`, check, `idli`) clones the commit to `~/idli-insights/core/<commit>`, makes
      `core/.venv` and refuses a contract or commit mismatch;
    - `IDLI_CORE` points at a dev checkout, and `IDLI_CORE_REPO` names another clone source;
    - `desktop/desktop/idli` now runs the pinned core.
  - **The app's own copies of the old scaffold were removed:** `lib/idlicli.py`, `lib/recstore.py` and
    `tests/test_scaffold_prose.py`, whose budget test lives in silo. Nothing else in the app imported them.
  - `install-idli.py` fetches the core as a new step 4, and needs git.
  - `make-idli-kit.sh` and both CI workflows use `desktop/`. The kit keeps its inner folder name `cowork/`, because
    installed copies live in `~/idli-insights/app/cowork`.
  - The fixture paths in four tests were fixed for the new depth.
- **The router** (`dgx/muse_prefix_proxy.py`) stays in io's benchmark folder. The live `muse-prefix-proxy.service`
  runs from there, and it serves both the core and the app.

## What we observed
- **`tests/test_core_import.py`: 6 passed.** It uses a stub core and covers:
  - the run-through;
  - refusing a contract mismatch;
  - refusing a wrong pinned commit;
  - the "fetch" hint when there is no core;
  - the guard that no core copy comes back into the app.
- **End to end, with a fresh `IDLI_HOME` and `IDLI_CORE_REPO` set to the local silo:**
  - `core.py fetch` cloned the pin and built its venv in 1.2 s (uv cache warm);
  - `desktop/idli version` answered "idli core 0.6.0 (contract 1, commit d65db832c3a8)";
  - on a copy of the 2026-11-21 held-out store (test account), `desktop/idli list mail --count` gave 190;
  - `desktop/idli ask "how many emails did I get in the last 60 days?"`, on the DGX 9B, gave 154 incoming, with
    `list mail --since 2026-09-30 --where direction='in' --count`.
- **The desktop CI set** (`tests`, `lib/test_ccproxy.py`, `lib/test_privacy.py`, with an empty HOME): 342 passed,
  6 skipped.
- **Silo's core tests:** 37 passed.
- **The kit** (`make-idli-kit.sh`, from commit 2f2ddea5): 1.2 MB. It carries `core.lock` and `desktop/core.py`. Run from the unpacked kit with a fresh `IDLI_HOME`, `core.py fetch` and `desktop/idli version` both worked. `install-idli.py --dry-run`, in an empty HOME with stand-in `claude`, `node`, `npm` and `paseo`, showed the new `core.py fetch` step before `setup-laptop`. A full install, with the real Paseo and the npm plugin build, was not rerun.

## Corrections to the owner's picture
- **Silo does mask, narrowly.** `ask --mapper remote` masks the question before idli-remote sees it
  (`privacy.mask_account_text`). The default mapper, the 9B, masks nothing.
- **Hosted Clef**, for chips and judging, sees questions and record text unmasked. That is fine on test accounts only.
- `core/lib/docmask.py` was copied from io, and nothing in the core imports it.

Whether the remote mapper's masking should move out of the core is left for the owner (silo `docs/clients.md`).

## Open
- **Push order:** the owner pushes silo `core-version` first. Other machines can't fetch the pin until then.
- **The app's chat doesn't call the core yet.** The left pane still runs the app's own modes. Moving it onto
  `idli ask` per sandbox (`IDLI_SANDBOX` per sandbox) is the next decision.
- **Windows:** `core/idli` is a shell script, so this is the same gap as the alpha's launchers.
- **Possible move to silo `deployment/`:** the router, once the live service can be restarted from a new path.
