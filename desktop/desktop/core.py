#!/usr/bin/env python3
"""The desktop app's core, called only through its `idli` command. Two ways to reach it:

  remote (the default once paired): silo's API runs `idli` in this person's own container on the server.
  python3 desktop/core.py pair URL [--label NAME]   show a code; send `pair <code>` to Idli on Signal; done
  python3 desktop/core.py unpair                    forget this computer's pairing (Signal `unpair` revokes it)
  desktop/idli sync                                 when paired: sync the scope picked on silo's setup page, on the
                                                    server (POST /v1/sync, the same as `sync` on Signal)

  local: the silo commit pinned in ../core.lock, run on this computer.
  python3 desktop/core.py fetch          clone the pinned commit to ~/idli-insights/core/<commit> and make its .venv

  python3 desktop/core.py                which core is used, and whether it matches the lock
  python3 desktop/core.py idli ARGS..    run idli on that core (desktop/idli does this)

  IDLI_CORE=/path/to/silo       use that checkout as it is (development). The contract is still checked.
  IDLI_CORE_REPO=<url or path>  clone from here instead of the lock's repo (a mirror, or an unpushed local silo)

Pairing is kept in ~/idli-insights/config/core-remote.json (0600). A silo Access token in the same config folder
(silo.json, silo-access.json or muse-access.json) is sent as Cloudflare Access headers, never printed.
The contract is silo's docs/clients.md: `idli version -o json` reports {"core", "contract", "commit"}, and a core
whose contract differs from the lock's is refused. Standard library only; Linux and macOS.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
LOCK = APP / "core.lock"
HOME = Path(os.environ.get("IDLI_HOME") or Path.home() / "idli-insights").expanduser()
CHECKED = ".desktop-contract"   # written in a fetched core after its contract checked out
REMOTE = HOME / "config" / "core-remote.json"
ACCESS_FILES = ("silo.json", "silo-access.json", "muse-access.json")


class CoreError(Exception):
    pass


def lock():
    return json.loads(LOCK.read_text())


def root(lk=None):
    """The silo checkout to use: IDLI_CORE, or the pinned one under ~/idli-insights/core."""
    if os.environ.get("IDLI_CORE"):
        return Path(os.environ["IDLI_CORE"]).expanduser().resolve()
    return HOME / "core" / (lk or lock())["commit"][:12]


def version(r):
    cli = r / "core" / "idli"
    if not cli.exists():
        raise CoreError(f"no core at {r}. Run: python3 {APP / 'desktop' / 'core.py'} fetch")
    p = subprocess.run([str(cli), "version", "-o", "json"], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise CoreError(f"the core at {r} has no `idli version` (it is older than the contract): "
                        f"{(p.stderr or p.stdout).strip()[:300]}")


def check(r=None):
    """The core's version info, if it honours the lock's contract (and, when pinned, is the locked commit)."""
    lk = lock()
    r = r or root(lk)
    info = version(r)
    if info.get("contract") != lk["contract"]:
        raise CoreError(f"the core at {r} speaks contract {info.get('contract')}, this app needs {lk['contract']}. "
                        "Update core.lock (or IDLI_CORE) to a matching core.")
    if not os.environ.get("IDLI_CORE") and info.get("commit") and info["commit"] != lk["commit"]:
        raise CoreError(f"the core at {r} is at {info['commit'][:12]}, the lock says {lk['commit'][:12]}. "
                        "Run fetch again.")
    return info


def _git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def fetch():
    lk = lock()
    if os.environ.get("IDLI_CORE"):
        return check()
    r = root(lk)
    if not (r / ".git").exists():
        if not shutil.which("git"):
            raise CoreError("git is needed to fetch the core")
        repo = os.environ.get("IDLI_CORE_REPO") or lk["repo"]
        tmp = r.with_name(r.name + ".partial")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        print(f"core: cloning {lk['commit'][:12]} from {repo}", flush=True)
        _git("clone", "-q", "--no-checkout", repo, str(tmp))
        _git("checkout", "-q", "--detach", lk["commit"], cwd=tmp)
        os.replace(tmp, r)
    venv = r / "core" / ".venv"
    if not (venv / "bin" / "python").exists():
        req = str(r / "core" / "requirements.txt")
        print(f"core: making {venv}", flush=True)
        if shutil.which("uv"):
            subprocess.run(["uv", "venv", "-q", "-p", "3.12", str(venv)], check=True)
            subprocess.run(["uv", "pip", "install", "-q", "-p", str(venv / "bin" / "python"), "-r", req], check=True)
        else:
            subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
            subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "-q", "-r", req], check=True)
    info = check(r)
    (r / CHECKED).write_text(str(info["contract"]))
    return info


# ---- remote: silo's API (bridges/api) ----

def _headers(token=None):
    h = {"Content-Type": "application/json", "User-Agent": "idli-desktop"}
    for name in ACCESS_FILES:
        f = HOME / "config" / name
        if f.exists():
            a = json.loads(f.read_text())
            if a.get("client_id") and a.get("client_secret"):
                h["CF-Access-Client-Id"], h["CF-Access-Client-Secret"] = a["client_id"], a["client_secret"]
            break
    if token:
        h["Authorization"] = "Bearer " + token
    return h


def _call(url, path, body=None, token=None, timeout=60):
    req = urllib.request.Request(url.rstrip("/") + path, None if body is None else json.dumps(body).encode(),
                                 _headers(token))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise CoreError(f"can't reach {url}: {getattr(e, 'reason', e)}")


def remote():
    """This computer's pairing, if it has one (and IDLI_CORE doesn't ask for a local checkout)."""
    if os.environ.get("IDLI_CORE") or not REMOTE.exists():
        return None
    return json.loads(REMOTE.read_text())


def remote_check(url):
    st, info = _call(url, "/v1/version")
    if st != 200:
        raise CoreError(f"{url} has no core API (HTTP {st})")
    if info.get("contract") != lock()["contract"]:
        raise CoreError(f"the core at {url} speaks contract {info.get('contract')}, this app needs "
                        f"{lock()['contract']}")
    return info


def pair(url, label=None, wait=600):
    info = remote_check(url)
    st, p = _call(url, "/v1/pair/start", {"label": label or socket.gethostname()})
    if st != 200:
        raise CoreError(f"pairing didn't start (HTTP {st})")
    # The server words the instruction (silo's /pair command); older servers send no `say`.
    say = p.get("say") or f"Send /pair {p['code']} to Idli on Signal."
    print(f"{say}\n\nWaiting (the code lasts 10 minutes)...", flush=True)
    end = time.time() + wait
    while time.time() < end:
        st, got = _call(url, "/v1/pair/claim", {"pair_id": p["pair_id"], "poll": p["poll"]})
        if st == 200:
            REMOTE.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(REMOTE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump({"url": url.rstrip("/"), "token": got["token"], "device_id": got.get("device_id"),
                           "google_email": got.get("google_email", ""), "core": info.get("core"),
                           "contract": info.get("contract")}, f)
            return got
        if st != 202:
            raise CoreError("the code expired or was already used. Run pair again for a new one.")
        time.sleep(2)
    raise CoreError("no `pair` message arrived in time. Run pair again for a new code.")


def remote_idli(r, args):
    st, out = _call(r["url"], "/v1/idli", {"args": args}, r["token"], timeout=900)
    if st == 401:
        raise CoreError("this computer isn't paired any more. Run: python3 desktop/core.py pair " + r["url"])
    if st != 200:
        raise CoreError(out.get("error") or f"HTTP {st}")
    sys.stdout.write(out.get("stdout", ""))
    sys.stderr.write(out.get("stderr", ""))
    return out.get("exit", 1)


def remote_sync(r, wait=True, every=float(os.environ.get("IDLI_SYNC_POLL", "5"))):
    """Paired: the server syncs this person's saved scope in their container. `sync gmail` and the like are not
    passed through: what to sync is chosen on the setup page (silo docs/sandboxes.md). Ctrl+C stops waiting only."""
    st, out = _call(r["url"], "/v1/sync", {}, r["token"])
    if st == 401:
        raise CoreError("this computer isn't paired any more. Run: python3 desktop/core.py pair " + r["url"])
    if st != 202:
        raise CoreError(out.get("error") or f"HTTP {st}")
    shown = 0
    while wait and out.get("state") == "running":
        time.sleep(every)
        out = _call(r["url"], "/v1/sync", None, r["token"])[1]
        for d in (out.get("done") or [])[shown:]:
            print(f"{d['step']}: {d.get('said', '')}", flush=True)
        shown = len(out.get("done") or [])
    if out.get("state") == "running":
        print("Syncing on the server. `desktop/idli sync` again shows how it went.")
        return 0
    for d in (out.get("done") or [])[shown:]:
        print(f"{d['step']}: {d.get('said', '')}")
    if out.get("state") != "done":
        print(f"The sync {out.get('state')}: {out.get('error', '')}", file=sys.stderr)
        return 1
    return 0


def idli(args):
    r = remote()
    if r:
        verb = next((a for a in args if not a.startswith("-v")), "")
        sys.exit(remote_sync(r) if verb == "sync" else remote_idli(r, args))
    lk = lock()
    r = root(lk)
    marker = r / CHECKED
    checked = marker.exists() and marker.read_text().strip() == str(lk["contract"])
    if os.environ.get("IDLI_CORE") or not checked:
        check(r)   # a development checkout is checked every time; a fetched one once
    cli = str(r / "core" / "idli")
    os.execv(cli, [cli, *args])


def main(argv):
    try:
        if argv[:1] == ["idli"]:
            idli(argv[1:])
        elif argv[:1] == ["pair"] and len(argv) >= 2:
            label = argv[argv.index("--label") + 1] if "--label" in argv[:-1] else None
            got = pair(argv[1], label)
            print(f"Paired" + (f" with {got['google_email']}'s workspace" if got.get("google_email") else "")
                  + ". desktop/idli now runs on the server.")
        elif argv[:1] == ["unpair"]:
            if REMOTE.exists():
                REMOTE.unlink()
            print("Forgot this computer's pairing (send `unpair` on Signal to revoke it on the server too).")
        elif argv[:1] == ["fetch"]:
            info = fetch()
            print(f"core {info['core']} (contract {info['contract']}) ready at {root()}")
        elif not argv and remote():
            r = remote()
            info = remote_check(r["url"])
            print(f"core {info['core']} (contract {info['contract']}) on {r['url']}, paired"
                  + (f" as {r['google_email']}" if r.get("google_email") else ""))
        elif not argv:
            info = check()
            print(f"core {info['core']} (contract {info['contract']}, commit {(info.get('commit') or '?')[:12]}) "
                  f"at {root()}")
        else:
            print(__doc__)
            return 2
    except (CoreError, subprocess.CalledProcessError, OSError) as e:
        print(f"core: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
