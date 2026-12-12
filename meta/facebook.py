#!/usr/bin/env python3
"""Facebook Page sync (Meta Graph API).

Usage:
    python3 meta/facebook.py           # daily: Page followers, new posts, insights for recent posts, earnings
    python3 meta/facebook.py --full    # refresh insights for every post (Sundays in the daily schedule)

Writes into STATS_DIR/Facebook/API/:
    facebook_page_history.csv     one row per run: followers, Page likes
    facebook_posts.csv            every post and reel with views, viewers, reactions, comments, shares,
                                  clicks, watch time and (where Meta shares it) earnings
    facebook_earnings_daily.csv   Page-level monetization earnings per day, when available

Meta has renamed Facebook metrics several times (v25 dropped reach/impressions for
post_media_view and post_total_media_view_unique), so every metric set has fallbacks and
anything Meta refuses is skipped with a note rather than stopping the run.
"""
import csv
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import append_csv, load_settings, stats_dir, write_csv  # noqa: E402
from meta.graph import Graph, GraphError, RateLimited, load_tokens  # noqa: E402

PAGE_COLUMNS = ["fetched_at", "page_name", "followers", "page_likes"]
POST_COLUMNS = ["id", "post_id", "video_id", "timestamp", "kind", "views", "viewers", "reactions", "comments",
                "shares", "clicks", "plays", "avg_watch_sec", "watch_hours", "earnings_usd", "caption",
                "permalink", "insights_at"]
POST_METRIC_SETS = [["post_media_view", "post_total_media_view_unique", "post_clicks"],
                    ["post_media_view", "post_total_media_view_unique"], ["post_media_view"]]
EARNINGS_METRICS = [["content_monetization_earnings"], ["page_total_monetization_earnings"],
                    ["page_content_monetization_earnings"]]
# content_monetization_earnings comes back as an integer in 1/100,000,000 of a dollar
# (e.g. 595000000 = $5.95). Checked against the Meta Business Suite exports.
EARNINGS_SCALE = 1e-8


def read_existing(path, key="id"):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as fh:
        return {r[key]: r for r in csv.DictReader(fh)}


def parse_ts(ts):
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")


def metric_values(resp):
    out = {}
    for item in resp.get("data", []):
        vals = item.get("values") or [{}]
        v = item.get("total_value", {}).get("value") if item.get("total_value") else vals[-1].get("value")
        name = item.get("name")
        # Meta can return the same metric twice (lifetime and day); a day value of 0 must not hide the lifetime one
        if name in out and out[name] not in (None, 0) and (v in (None, 0) or item.get("period") != "lifetime"):
            continue
        out[name] = v
    return out


def first_working(g, path, metric_sets, **params):
    for metrics in metric_sets:
        try:
            return metric_values(g.get(path, metric=",".join(metrics), **params))
        except GraphError as e:
            if e.code in (1, 2, 10, 100, 200):  # unknown/unsupported for this object: try the next set
                continue
            raise
    return {}


def num(v):
    if isinstance(v, dict):  # e.g. reactions by type
        return sum(x for x in v.values() if isinstance(x, (int, float)))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def page_snapshot(g, tok, out_dir, now):
    try:
        p = g.get(tok["page_id"], fields="name,followers_count,fan_count")
    except GraphError as e:
        print("  followers_count not available (%s); using fan_count" % e)
        p = g.get(tok["page_id"], fields="name,fan_count")
    followers = p.get("followers_count", p.get("fan_count"))
    append_csv(out_dir / "facebook_page_history.csv", {
        "fetched_at": now.isoformat(timespec="seconds"), "page_name": p.get("name"),
        "followers": followers, "page_likes": p.get("fan_count")}, PAGE_COLUMNS)
    print("Page: %s, %s followers." % (p.get("name"), followers))


def list_posts(g, tok):
    fields = ("id,message,created_time,permalink_url,status_type,attachments{media_type,target},"
              "shares,reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)")
    posts = list(g.paged("%s/posts" % tok["page_id"], fields=fields, limit=100))
    reels = {}
    base = "id,description,created_time,permalink_url,post_id"
    for fields in (base + ",likes.summary(total_count).limit(0),comments.summary(total_count).limit(0)", base):
        try:
            for r in g.paged("%s/video_reels" % tok["page_id"], fields=fields, limit=100):
                reels[r["id"]] = r
            break
        except GraphError as e:
            reels = {}
            if fields == base:
                print("  couldn't list Reels separately (%s); Reels in the feed are still included." % e)
    return posts, reels


def reel_as_post(r):
    """A Reel that never appears in the Page feed, shaped like a /posts item."""
    return {"id": r["id"], "created_time": r.get("created_time"), "message": r.get("description"),
            "permalink_url": r.get("permalink_url") or "https://www.facebook.com/reel/%s/" % r["id"],
            "reactions": {"summary": {"total_count": ((r.get("likes") or {}).get("summary") or {}).get("total_count")}},
            "comments": r.get("comments")}


def video_id_of(post):
    for a in (post.get("attachments") or {}).get("data", []):
        tid = (a.get("target") or {}).get("id")
        if tid and (a.get("media_type") in ("video", "reel") or "video" in (post.get("status_type") or "")):
            return tid
    link = post.get("permalink_url") or ""
    if "/reel/" in link:
        return link.rstrip("/").split("/reel/")[1].split("/")[0].split("?")[0]
    return None


def kind_of(post, is_reel):
    if is_reel or "/reel/" in (post.get("permalink_url") or ""):
        return "reel"
    types = [a.get("media_type") for a in (post.get("attachments") or {}).get("data", [])]
    if "video" in types:
        return "video"
    if "photo" in types or "album" in types:
        return "photo"
    if "link" in types or "share" in types:
        return "link"
    return "status"


def video_metrics(g, video_id):
    """Reels and videos keep their numbers on /video_insights. Unknown names are ignored."""
    try:
        vals = metric_values(g.get("%s/video_insights" % video_id))
    except GraphError:
        return {}
    out = {
        # fb_reels_total_plays counts replays, like "Views" in Meta Business Suite; take the largest count given
        "plays": max([v for v in (num(vals.get(k)) for k in ("fb_reels_total_plays", "blue_reels_play_count",
                                                              "total_video_views")) if v is not None], default=None),
        "viewers": num(vals.get("post_impressions_unique") or vals.get("total_video_views_unique")),
        "avg_watch_sec": num(vals.get("post_video_avg_time_watched") or vals.get("total_video_avg_time_watched")),
    }
    total_ms = num(vals.get("post_video_view_time") or vals.get("total_video_view_total_time"))
    if total_ms is not None:
        out["watch_hours"] = round(total_ms / 1000 / 3600, 2)
    if out["avg_watch_sec"] is not None and out["avg_watch_sec"] > 1000:  # Meta reports milliseconds
        out["avg_watch_sec"] = round(out["avg_watch_sec"] / 1000, 2)
    try:  # per-video earnings are optional; Meta often answers code 1 for them
        earn = first_working(g, "%s/video_insights" % video_id, [["monetization_approximate_earnings"]], period="lifetime")
        if earn:
            out["earnings_usd"] = num(next(iter(earn.values())))
    except GraphError:
        pass
    return out


def posts_sync(g, tok, out_dir, now, full, refresh_days):
    print("Listing posts...")
    posts, reels = list_posts(g, tok)
    reel_by_post = {r.get("post_id"): r for r in reels.values() if r.get("post_id")}
    def match(p):
        reel = reel_by_post.get(p["id"]) or reel_by_post.get(p["id"].split("_")[-1])
        vid = (reel or {}).get("id") or video_id_of(p)
        if not reel and vid in reels:
            reel = reels[vid]
        if not reel and p["id"].split("_")[-1] in reels:  # a Reel's post id is often its video id
            reel = reels[p["id"].split("_")[-1]]
            vid = reel["id"]
        return reel, vid

    used = {(match(p)[0] or {}).get("id") for p in posts}
    extra = [reel_as_post(r) for rid, r in reels.items() if rid not in used and r.get("created_time")]
    print("  %d posts, %d reels (%d of them only on the Reels tab)" % (len(posts), len(reels), len(extra)))
    posts = posts + extra
    path = out_dir / "facebook_posts.csv"
    existing = read_existing(path)
    cutoff = now - dt.timedelta(days=refresh_days)
    stamp = now.isoformat(timespec="seconds")
    rows, refreshed, stopped = [], 0, None
    for p in posts:
        reel, vid = match(p)
        old = existing.get(p["id"], {})
        row = {k: old.get(k) for k in POST_COLUMNS}
        row.update({
            "id": p["id"], "post_id": p["id"].split("_")[-1], "video_id": vid, "timestamp": p.get("created_time"),
            "kind": kind_of(p, bool(reel)),
            "reactions": ((p.get("reactions") or {}).get("summary") or {}).get("total_count"),
            "comments": ((p.get("comments") or {}).get("summary") or {}).get("total_count"),
            "shares": (p.get("shares") or {}).get("count", 0),
            "caption": " ".join((p.get("message") or (reel or {}).get("description") or "").split()),
            "permalink": p.get("permalink_url") or (reel or {}).get("permalink_url"),
        })
        due = full or not old.get("insights_at") or parse_ts(p["created_time"]) >= cutoff
        if due and not stopped:
            try:
                m = {}
                if row["kind"] != "reel":  # Reels have no /insights edge; their numbers are on /video_insights
                    try:
                        m = first_working(g, "%s/insights" % p["id"], POST_METRIC_SETS)
                    except GraphError:
                        # Some videos and Reels refuse /insights (code 1); try their video id, or the post id as one
                        vid = vid or p["id"].split("_")[-1]
                        m = {}
                if m:
                    row["views"] = num(m.get("post_media_view"))
                    row["viewers"] = num(m.get("post_total_media_view_unique"))
                    row["clicks"] = num(m.get("post_clicks"))
                if row["kind"] != "reel":  # photo and link posts carry their earnings on /insights too
                    try:
                        earn = first_working(g, "%s/insights" % p["id"], [["monetization_approximate_earnings"]],
                                             period="lifetime")
                        if num(earn.get("monetization_approximate_earnings")) is not None:
                            row["earnings_usd"] = num(earn.get("monetization_approximate_earnings"))
                    except GraphError:
                        pass
                if vid:
                    vm = video_metrics(g, vid)
                    for k, v in vm.items():
                        if v is not None:
                            row[k] = v
                    if vm.get("plays") and float(row.get("views") or 0) < vm["plays"]:
                        row["views"] = vm["plays"]  # Reel plays incl. replays = "Views" in Business Suite
                row["insights_at"] = stamp
                refreshed += 1
                if refreshed % 50 == 0:
                    print("  insights for %d posts..." % refreshed)
            except RateLimited as e:
                stopped = str(e)
            except GraphError as e:
                print("  skipped insights for %s: %s" % (p["id"], e))
        rows.append(row)
    write_csv(path, rows, POST_COLUMNS)
    with_views = sum(1 for r in rows if r.get("views") not in (None, ""))
    with_earn = sum(1 for r in rows if r.get("earnings_usd") not in (None, ""))
    print("Posts: %d (%d refreshed), %d with views, %d with per-post earnings." % (len(rows), refreshed, with_views, with_earn))
    if stopped:
        print("Stopped early: %s The next run continues." % stopped)


def earnings_sync(g, tok, out_dir):
    path = out_dir / "facebook_earnings_daily.csv"
    daily = read_existing(path, key="date")
    today = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - dt.timedelta(days=730)
    if daily:
        start = max(start, dt.datetime.strptime(max(daily), "%Y-%m-%d").replace(tzinfo=dt.timezone.utc) - dt.timedelta(days=3))
    for metrics in EARNINGS_METRICS:
        got, window = 0, start
        while window < today:
            end = min(window + dt.timedelta(days=90), today)
            try:
                resp = g.get("%s/insights" % tok["page_id"], metric=",".join(metrics), period="day",
                             since=int(window.timestamp()), until=int(end.timestamp()))
            except GraphError:
                break
            for item in resp.get("data", []):
                for v in item.get("values", []):
                    value = num(v.get("value"))
                    if value is not None and metrics[0] == "content_monetization_earnings":
                        value *= EARNINGS_SCALE
                    if v.get("end_time") and value is not None:
                        t = dt.datetime.strptime(v["end_time"][:19], "%Y-%m-%dT%H:%M:%S") - dt.timedelta(hours=12)
                        daily[t.strftime("%Y-%m-%d")] = {"date": t.strftime("%Y-%m-%d"), "earnings_usd": round(value, 4)}
                        got += 1
            window = end
        if got:
            write_csv(path, sorted(daily.values(), key=lambda r: r["date"]), ["date", "earnings_usd"])
            total = sum(float(r["earnings_usd"]) for r in daily.values())
            print("Earnings: %d days (%s to %s), $%.2f in total, using %s." % (len(daily), min(daily), max(daily), total, metrics[0]))
            return
    print("Earnings: Meta returned no Page-level earnings (needs monetization insights access).")


def main():
    s = load_settings()
    tok = load_tokens()
    g = Graph(tok["page_token"], s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    out_dir = stats_dir(s) / "Facebook" / "API"
    now = dt.datetime.now(tz)
    full = "--full" in sys.argv
    page_snapshot(g, tok, out_dir, now)
    try:
        posts_sync(g, tok, out_dir, now, full, int(s.get("FACEBOOK_REFRESH_DAYS") or 60))
    except RateLimited as e:
        print("Stopped early: %s" % e)
    earnings_sync(g, tok, out_dir)
    print("API calls: %d, peak usage %d%% of Meta's limit." % (g.calls, g.usage))
    print("Saved to %s" % out_dir)


if __name__ == "__main__":
    main()
