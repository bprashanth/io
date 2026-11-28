#!/usr/bin/env python3
"""The desktop app's core: the silo commit pinned in ../core.lock, called only through its `idli` command.

  python3 desktop/core.py                where the core is, and whether it matches the lock
  python3 desktop/core.py fetch          clone the pinned commit to ~/idli-insights/core/<commit> and make its .venv
  python3 desktop/core.py idli ARGS..    run the core's idli (desktop/idli does this)

  IDLI_CORE=/path/to/silo       use that checkout as it is (development). The contract is still checked.
  IDLI_CORE_REPO=<url or path>  clone from here instead of the lock's repo (a mirror, or an unpushed local silo)

The contract is silo's docs/clients.md: `idli version -o json` reports {"core", "contract", "commit"}, and a core
whose contract differs from the lock's is refused. Standard library only; Linux and macOS.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
LOCK = APP / "core.lock"
HOME = Path(os.environ.get("IDLI_HOME") or Path.home() / "idli-insights").expanduser()
CHECKED = ".desktop-contract"   # written in a fetched core after its contract checked out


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


def idli(args):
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
        elif argv[:1] == ["fetch"]:
            info = fetch()
            print(f"core {info['core']} (contract {info['contract']}) ready at {root()}")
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
