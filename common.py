"""Shared helpers: settings loading and small file utilities. Standard library only."""
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = ROOT / "settings.env"


def load_settings():
    """Read KEY=VALUE lines from settings.env (environment variables win)."""
    if not SETTINGS_FILE.exists():
        sys.exit(
            "settings.env not found.\n"
            "Copy settings.example.env to settings.env and fill in your Client key and secret."
        )
    settings = {}
    for line in SETTINGS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        settings[key.strip()] = value.strip().strip('"').strip("'")
    for key in list(settings):
        if os.environ.get(key):
            settings[key] = os.environ[key]
    return settings


def require(settings, *keys):
    missing = [k for k in keys if not settings.get(k)]
    if missing:
        sys.exit("Missing in settings.env: " + ", ".join(missing))


def stats_dir(settings):
    require(settings, "STATS_DIR")
    path = Path(settings["STATS_DIR"]).expanduser()
    if not path.exists():
        sys.exit("STATS_DIR does not exist: %s" % path)
    return path


def write_csv(path, rows, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in columns})
    tmp.replace(path)


def append_csv(path, row, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, columns, extrasaction="ignore")
        if new:
            writer.writeheader()
        writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in columns})
