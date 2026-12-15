#!/usr/bin/env python3
"""Move the logins (.tokens/*.json) between your computer and the cloud runner.

    python3 cloud/tokens.py bundle [NAME ...]     on your computer: print the logins as one JSON bundle
                                                  (all of them, or only NAME.json) for ./cloud/setup.sh
    python3 cloud/tokens.py unpack RUNNER APP     in the cloud: settings.env and .tokens/ for the run
    python3 cloud/tokens.py pack RUNNER APP       in the cloud: store the logins again, encrypted

Some logins renew themselves on every run (TikTok, Threads), so the cloud keeps its own copy:
RUNNER/tokens.enc, encrypted with the TOKENS_KEY secret (openssl, AES-256). A bundle sent with
./cloud/setup.sh tokens arrives as the TOKENS_UPDATE secret and is laid over that copy once.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def state(tok_dir):
    return {p.name: p.read_text() for p in sorted(tok_dir.glob("*.json"))}


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def openssl(args, data):
    if not os.environ.get("TOKENS_KEY"):
        sys.exit("The TOKENS_KEY secret is missing. Run ./cloud/setup.sh install again on your computer.")
    out = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass", "env:TOKENS_KEY"] + args,
                         input=data, capture_output=True)
    if out.returncode:
        sys.exit("openssl failed: %s" % out.stderr.decode(errors="replace").strip())
    return out.stdout


def write(tok_dir, files):
    tok_dir.mkdir(exist_ok=True)
    for name, text in files.items():
        if "/" in name or not name.endswith(".json"):
            continue
        p = tok_dir / name
        p.write_text(text)
        os.chmod(p, 0o600)


def unpack(runner, app):
    settings = os.environ.get("SETTINGS_ENV", "")
    if not settings.strip():
        sys.exit("The SETTINGS_ENV secret is missing. Run ./cloud/setup.sh install on your computer.")
    (app / "settings.env").write_text(settings)
    tok_dir = app / ".tokens"
    stored = {}
    if (runner / "tokens.enc").exists():
        stored = json.loads(openssl(["-d"], (runner / "tokens.enc").read_bytes()))
    write(tok_dir, stored)
    # digest of the stored copy, so pack knows whether anything new has to be saved
    (Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "tokens.sha").write_text(digest(stored))
    update = json.loads(os.environ.get("TOKENS_UPDATE") or "{}")
    applied = (runner / "tokens-applied.txt").read_text().strip() if (runner / "tokens-applied.txt").exists() else ""
    if update.get("id") and update["id"] != applied:
        write(tok_dir, update.get("files", {}))
        (runner / "tokens-applied.txt").write_text(update["id"] + "\n")
        print("Applied the logins sent on %s: %s" % (update["id"], ", ".join(sorted(update.get("files", {})))))
    print("Logins in use: %s" % (", ".join(n[:-5] for n in sorted(state(tok_dir))) or "none"))


def pack(runner, app):
    files = state(app / ".tokens")
    before = (Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "tokens.sha").read_text().strip()
    if files and (digest(files) != before or not (runner / "tokens.enc").exists()):
        (runner / "tokens.enc").write_bytes(openssl(["-salt"], json.dumps(files).encode()))
        print("Saved the renewed logins.")
    else:
        print("Logins unchanged.")


def bundle(names):
    tok_dir = Path(__file__).resolve().parent.parent / ".tokens"
    files = state(tok_dir)
    if names:
        files = {n: t for n, t in files.items() if n[:-5] in names or n in names}
    if not files:
        sys.exit("No logins found in .tokens/ to send.")
    print(json.dumps({"id": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": files}))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "bundle":
        bundle(sys.argv[2:])
    elif cmd in ("unpack", "pack") and len(sys.argv) == 4:
        (unpack if cmd == "unpack" else pack)(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
