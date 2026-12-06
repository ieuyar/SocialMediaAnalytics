#!/usr/bin/env python3
"""Pull Instagram posts, reels and stories with their insights.

Usage:
    python3 meta/instagram.py           # daily: new posts + insights for posts from the last REFRESH_DAYS
    python3 meta/instagram.py --full    # refresh insights for every post (do this now and then, e.g. weekly)

Writes into STATS_DIR/Instagram/API/:
    instagram_posts.csv              every post and reel, with its latest insights
    instagram_stories.csv            every story seen by a sync (Meta only shares stories for 24 hours,
                                     so the daily run collects each one while it's live)
    instagram_profile_history.csv    one row per run: followers, following, media count
"""
import csv
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import append_csv, load_settings, stats_dir, write_csv  # noqa: E402
from meta.graph import Graph, GraphError, RateLimited, load_tokens  # noqa: E402

POST_COLUMNS = ["id", "timestamp", "media_type", "product_type", "views", "reach", "likes", "comments",
                "shares", "saves", "follows", "profile_visits", "total_interactions", "caption", "permalink",
                "insights_at"]
STORY_COLUMNS = ["id", "timestamp", "media_type", "views", "reach", "replies", "shares", "follows",
                 "profile_visits", "total_interactions", "caption", "permalink", "insights_at"]
PROFILE_COLUMNS = ["fetched_at", "username", "followers", "following", "media_count"]

# Metrics per kind, best first. If Meta refuses a set (older posts, changed metrics), the next one is tried.
REEL_METRICS = [["views", "reach", "likes", "comments", "shares", "saved", "total_interactions"],
                ["views", "reach", "saved", "shares"], ["reach"]]
FEED_METRICS = [["views", "reach", "likes", "comments", "shares", "saved", "follows", "profile_visits", "total_interactions"],
                ["views", "reach", "saved", "shares"], ["reach"]]
STORY_METRICS = [["views", "reach", "replies", "shares", "follows", "profile_visits", "total_interactions"],
                 ["views", "reach", "replies"], ["reach"]]
METRIC_TO_COLUMN = {"saved": "saves"}


def read_existing(path):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["id"]: r for r in csv.DictReader(fh)}


def parse_ts(ts):
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")


def insights(g, media_id, metric_sets):
    for metrics in metric_sets:
        try:
            resp = g.get("%s/insights" % media_id, metric=",".join(metrics))
        except GraphError as e:
            if e.code in (10, 100):  # metric not available for this media; try a smaller set
                continue
            raise
        out = {}
        for item in resp.get("data", []):
            if item.get("total_value"):
                value = item["total_value"].get("value")
            else:
                vals = item.get("values") or [{}]
                value = vals[0].get("value")
            out[METRIC_TO_COLUMN.get(item["name"], item["name"])] = value
        return out
    return {}


def kind(media):
    return "reel" if media.get("media_product_type") == "REELS" else "feed"


def sync(full=False):
    s = load_settings()
    tok = load_tokens()
    if not tok.get("ig_user_id"):
        sys.exit("No Instagram account is linked to the connected Page. Link them in Meta Business Suite, then run meta/login.py again.")
    out_dir = stats_dir(s) / "Instagram" / "API"
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    refresh_days = int(s.get("INSTAGRAM_REFRESH_DAYS") or 60)
    g = Graph(tok["page_token"], s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    ig = tok["ig_user_id"]
    now = dt.datetime.now(tz)
    stamp = now.isoformat(timespec="seconds")
    stopped = None

    print("Fetching profile...")
    p = g.get(ig, fields="username,followers_count,follows_count,media_count")
    append_csv(out_dir / "instagram_profile_history.csv", {
        "fetched_at": stamp, "username": p.get("username"), "followers": p.get("followers_count"),
        "following": p.get("follows_count"), "media_count": p.get("media_count")}, PROFILE_COLUMNS)

    print("Listing posts...")
    fields = "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"
    media = list(g.paged("%s/media" % ig, fields=fields, limit=100))
    print("  %d posts" % len(media))

    posts_file = out_dir / "instagram_posts.csv"
    existing = read_existing(posts_file)
    cutoff = now - dt.timedelta(days=refresh_days)
    rows, refreshed = [], 0
    for m in media:
        old = existing.get(m["id"], {})
        row = {k: old.get(k) for k in POST_COLUMNS}
        row.update({
            "id": m["id"], "timestamp": m.get("timestamp"), "media_type": m.get("media_type"),
            "product_type": m.get("media_product_type"), "likes": m.get("like_count"),
            "comments": m.get("comments_count"), "permalink": m.get("permalink"),
            "caption": " ".join((m.get("caption") or "").split()),
        })
        due = full or not old.get("insights_at") or parse_ts(m["timestamp"]) >= cutoff
        if due and not stopped:
            try:
                row.update(insights(g, m["id"], REEL_METRICS if kind(m) == "reel" else FEED_METRICS))
                row["insights_at"] = stamp
                refreshed += 1
                if refreshed % 50 == 0:
                    print("  insights for %d posts..." % refreshed)
            except RateLimited as e:
                stopped = str(e)
            except GraphError as e:
                print("  skipped insights for %s: %s" % (m["id"], e))
        rows.append(row)
    write_csv(posts_file, rows, POST_COLUMNS)

    print("Fetching live stories...")
    stories_file = out_dir / "instagram_stories.csv"
    stories = read_existing(stories_file)
    live = 0
    if not stopped:
        try:
            for st in g.paged("%s/stories" % ig, fields="id,caption,media_type,timestamp,permalink"):
                row = {k: stories.get(st["id"], {}).get(k) for k in STORY_COLUMNS}
                row.update({"id": st["id"], "timestamp": st.get("timestamp"), "media_type": st.get("media_type"),
                            "permalink": st.get("permalink"), "caption": " ".join((st.get("caption") or "").split())})
                row.update(insights(g, st["id"], STORY_METRICS))
                row["insights_at"] = stamp
                stories[st["id"]] = row
                live += 1
        except RateLimited as e:
            stopped = str(e)
    write_csv(stories_file, sorted(stories.values(), key=lambda r: r.get("timestamp") or ""), STORY_COLUMNS)

    print("\nDone: %d posts (%d refreshed), %d live stories saved (%d stories collected so far), %s followers."
          % (len(rows), refreshed, live, len(stories), p.get("followers_count")))
    print("API calls: %d, peak usage %d%% of Meta's limit." % (g.calls, g.usage))
    if stopped:
        print("Stopped early: %s Older posts keep their previous numbers; the next run continues." % stopped)
    print("Saved to %s" % out_dir)


if __name__ == "__main__":
    sync(full="--full" in sys.argv)
