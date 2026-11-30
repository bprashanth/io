# 2026-11-28: the desktop app pairs through Signal and runs `idli` on the server

Follows [2026-11-28T1751-core-and-clients.md](2026-11-28T1751-core-and-clients.md).

## What the owner wanted
- **Make the app's chat call the core.** The owner asked whether a server API would be simpler than a CLI installed
  on each computer: no install, no Windows work, with users in containers on the server and POC users told and
  asked for consent.
- **Reuse Signal onboarding's identity,** with the "send this code to Signal" flow.
- **Ground rules:**
  - don't break the Signal flow;
  - test it;
  - document the Signal changes and leave a handoff for silo's agents;
  - use a new silo branch, so other agents can diff it against `idli_talk`;
  - update the chronology and narrative.

## Decisions
- **Server API over an installed CLI.** I agreed: the models already read content on the DGX, so a server-side store
  adds data at rest, not new exposure.
- **Identity:** the Signal account ID (ACI), which onboarding already maps to a `tester_id` and a private sandbox.
  - A pasted setup link needed no Signal change, but a forwarded live link could pair a computer.
  - **The owner chose `pair <code>` from the Signal DM.**
- **One container per call, per tester.** The core's store can read files, and `idli query` runs SQL a model
  writes. A shared process would let one tester read another's sandbox. That was shown with a canary, below.

## What was built
- **Silo,** branch `signal-desktop` (commit `456d8f7`, from `core-version`):
  - `bridges/onboard/store.py` gains device pairing, additively;
  - the multi-tester bot gains `pair <code>`, `unpair`, and a paired count in `status`;
  - `bridges/api/` is new: the pairing endpoints, `POST /v1/idli`, and the `silo-core:<VERSION>` image;
  - docs, and a review note `handoff/signal-desktop.md`.

  The live bots run from the main silo checkout, which went back to `idli_talk` before any of this. The work was
  done in a git worktree (`../silo-signal-desktop`), so the bots never ran the new code.
- **io:**
  - `desktop/desktop/core.py` gains `pair URL`, `unpair`, and a remote mode for `desktop/idli`, with the token at
    0600 and never printed;
  - `install-idli.py --pair URL`;
  - `tests/test_core_remote.py` (4 tests, with a stand-in API);
  - `desktop/README.md`.

## What we observed
- **Silo:**
  - `test_onboard`, `test_bridge` and `test_api` gave 21 OK. The first two (14) also pass on `idli_talk` with
    core's venv.
  - Core: 37 OK.
  - **`ContainerWall`:** tester A reads its own canary in its container, and tester B can't. The same query run on
    the host does read it.
- **io:** the desktop CI set (empty HOME) gave 346 passed, 6 skipped.
- **End to end on the DGX** (API on loopback with the Docker runner, and a copy of the 2026-11-21 held-out store for
  the test account):
  - `core.py pair` showed `pair 186610`. Sending it through the bot's `handle_multi_turn` paired the computer.
  - `desktop/idli list mail --count` took 0.5 s (190).
  - `desktop/idli ask …` took 2.7 s and gave 154, the same as a local run, through the 9B.
  - `sync` was refused.
  - After `unpair`, the app said it isn't paired any more.
  - No tokens appeared in the API log, and no containers were left behind.

## Open
- **Not live yet:**
  - `silo.idli.cc` has no route to the API (or to `/setup/*`);
  - the bot runs single-peer mode, which has no pairing;
  - there has been no pass over real Signal.

  The order is in silo `handoff/signal-desktop.md`.
- **The chat isn't on the core yet.** The left pane still runs the app's own modes. Putting it on `desktop/idli ask`
  is the next step, now that `idli` works the same way locally and paired.
- **Signal's own turns** still run `core/idli` on the host, not in the container.
