#!/usr/bin/env python3
"""Facebook Page sync (Meta Graph API).

Usage:
    python3 meta/facebook.py

For now it records the Page's follower and like counts once per run, into
STATS_DIR/Facebook/API/facebook_page_history.csv. Per-post insights come next;
until then, Facebook posts come from Meta Business Suite exports.
"""
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import append_csv, load_settings, stats_dir  # noqa: E402
from meta.graph import Graph, GraphError, load_tokens  # noqa: E402

PAGE_COLUMNS = ["fetched_at", "page_name", "followers", "page_likes"]


def sync():
    s = load_settings()
    tok = load_tokens()
    g = Graph(tok["page_token"], s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    out_dir = stats_dir(s) / "Facebook" / "API"

    print("Fetching Page...")
    try:
        p = g.get(tok["page_id"], fields="name,followers_count,fan_count")
    except GraphError as e:
        # followers_count needs pages_read_engagement; fall back to the public like count
        print("  followers_count not available (%s); trying fan_count only" % e)
        p = g.get(tok["page_id"], fields="name,fan_count")
    followers = p.get("followers_count", p.get("fan_count"))
    append_csv(out_dir / "facebook_page_history.csv", {
        "fetched_at": dt.datetime.now(tz).isoformat(timespec="seconds"),
        "page_name": p.get("name"), "followers": followers, "page_likes": p.get("fan_count"),
    }, PAGE_COLUMNS)
    print("Done: %s has %s followers (%s Page likes)." % (p.get("name"), followers, p.get("fan_count")))
    print("Saved to %s" % out_dir)


if __name__ == "__main__":
    sync()
