#!/usr/bin/env python3
"""Combine Instagram, Facebook, TikTok, Threads and YouTube data into one dashboard_data.csv.

Reads from STATS_DIR:
    Instagram/Posts/*.csv, Instagram/Stories/*.csv   Meta Business Suite exports (history)
    Instagram/API/*.csv                              written by meta/instagram.py
    Facebook/API/facebook_posts.csv                  written by meta/facebook.py
    Facebook/Posts/*.csv                             Meta Business Suite exports
    TikTok/tiktok_videos.csv                         written by tiktok/sync.py
    TikTok/tiktok_business_videos.csv                written by tiktok/business.py (optional)
    Threads/threads_posts.csv                        written by threads/sync.py
    YouTube/youtube_videos.csv                       written by youtube/sync.py
Writes:
    STATS_DIR/dashboard_data.csv                     one row per post or story
    STATS_DIR/followers_history.csv                  follower count per platform per sync

Usage:
    python3 build_dashboard_data.py
"""
import csv
import datetime as dt
from collections import Counter
from zoneinfo import ZoneInfo

import countries
from common import load_settings, stats_dir, write_csv

COLUMNS = ["id", "platform", "content", "format", "date", "year", "month", "weekday", "hour", "time",
           "views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits",
           "replies", "link_clicks", "watch_hours", "duration_sec", "er_base", "earnings_usd", "country", "caption", "link"]

# Reels and videos are the same thing for this dashboard, so both map to "Reel".
META_FORMATS = {"IG reel": "Reel", "IG carousel": "Carousel", "IG image": "Photo", "IG video": "Reel",
                "IG story": "Story", "Reel": "Reel", "Reels": "Reel", "Photo": "Photo", "Photos": "Photo",
                "Videos": "Reel", "Video": "Reel", "Links": "Link", "Link": "Link", "Content": "Other"}


def texts(caption, *more):
    """The caption as shown (first 100 characters) plus the full text, which the country guess reads."""
    caption = " ".join((caption or "").split())
    return {"caption": caption[:100], "_text": " ".join([caption] + [m for m in more if m])}


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def first(d, *keys):
    for k in keys:
        v = num(d.get(k))
        if v is not None:
            return v
    return None


def clean(v):
    return int(v) if isinstance(v, float) and v.is_integer() else v


EARNINGS_COLUMNS = ["Approximate earnings (USD)", "Estimated earnings (USD)",
                    "Approximate content monetization earnings", "Content monetization (USD)"]
STARS_COLUMNS = ["Stars (USD)", "Estimated stars earnings (USD)"]


def earnings(d):
    """Facebook monetization in USD: content monetization plus Stars. Exports name these columns differently."""
    content = [v for v in (num(d.get(c)) for c in EARNINGS_COLUMNS) if v is not None]
    stars = [v for v in (num(d.get(c)) for c in STARS_COLUMNS) if v is not None]
    if not content and not stars:
        return None
    return round(max(content, default=0) + max(stars, default=0), 4)


def meta_rows(base):
    rows = {}
    sources = [("Instagram", "Post", base / "Instagram" / "Posts"),
               ("Instagram", "Story", base / "Instagram" / "Stories"),
               ("Facebook", "Post", base / "Facebook" / "Posts")]
    for platform, content, folder in sources:
        for f in sorted(folder.glob("*.csv")) if folder.exists() else []:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                for d in csv.DictReader(fh):
                    if not d.get("Post ID") or not d.get("Publish time"):
                        continue
                    cands = [v for v in (num(d.get("Views")), num(d.get("Plays")), num(d.get("Impressions"))) if v is not None]
                    views = max(cands) if cands else None
                    t = dt.datetime.strptime(d["Publish time"], "%m/%d/%Y %H:%M")
                    ptype = d.get("Post type") or ""
                    sec = num(d.get("Seconds viewed"))
                    r = {
                        "id": ("IG" if platform == "Instagram" else "FB") + d["Post ID"],
                        "platform": platform, "content": content, "format": META_FORMATS.get(ptype, ptype or "Other"),
                        "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
                        "weekday": t.strftime("%a"), "hour": t.hour, "time": t.strftime("%H:%M"), "views": views,
                        "reach": first(d, "Reach", "Viewers"), "likes": first(d, "Likes", "Reactions"),
                        "comments": first(d, "Comments"), "shares": first(d, "Shares"), "saves": first(d, "Saves"),
                        "follows": first(d, "Follows", "Net follows"), "profile_visits": first(d, "Profile visits"),
                        "replies": first(d, "Replies"), "link_clicks": first(d, "Link clicks", "Link Clicks"),
                        "watch_hours": round(sec / 3600, 2) if sec is not None else None,
                        "duration_sec": first(d, "Duration (sec)"),
                        "er_base": max([v for v in (first(d, "Reach", "Viewers"), views) if v is not None], default=None),
                        "earnings_usd": earnings(d),
                        **texts(d.get("Description") or d.get("Title")),
                        "link": d.get("Permalink") or "",
                    }
                    key = (platform, d["Post ID"])
                    old = rows.get(key)
                    if old is None or (views or -1) >= (old["views"] or -1):
                        rows[key] = r
    return list(rows.values())


def tiktok_rows(base):
    """TikTok videos. tiktok/sync.py gives views, likes, comments and shares; tiktok/business.py, when set up,
    adds reach, saves and watch time. With both, each video gets the larger value of each metric."""
    def read(name):
        f = base / "TikTok" / name
        if not f.exists():
            return {}
        with open(f, encoding="utf-8", newline="") as fh:
            return {d["video_id"]: d for d in csv.DictReader(fh) if d.get("video_id")}

    personal, business = read("tiktok_videos.csv"), read("tiktok_business_videos.csv")
    if not personal and not business:
        print("No TikTok data yet (run tiktok/sync.py or tiktok/business.py first). Skipping TikTok.")
        return []
    out = []
    for vid in sorted(set(personal) | set(business)):
        p, b = personal.get(vid, {}), business.get(vid, {})
        d = b or p
        best = lambda k: max([v for v in (num(p.get(k)), num(b.get(k))) if v is not None], default=None)  # noqa: E731
        views = best("views")
        reach = num(b.get("reach")) or None
        out.append({
            "id": "TT" + vid, "platform": "TikTok", "content": "Post", "format": "Reel",
            "date": d["date"], "year": d["year"], "month": d["month"], "weekday": d["weekday"], "hour": d["hour"],
            "time": (d.get("published_at") or "")[11:16],
            # Without the business API TikTok has no reach, so views stand in for it
            "views": views, "reach": reach if reach is not None else views,
            "likes": best("likes"), "comments": best("comments"), "shares": best("shares"),
            # TikTok has no insights for its oldest videos and returns 0 there: treat that as unknown
            "saves": num(b.get("saves")), "watch_hours": num(b.get("watch_hours")) or None,
            "follows": num(b.get("follows")), "profile_visits": num(b.get("profile_visits")),
            "duration_sec": best("duration_sec"),
            # Engagement rate per view, like Threads and YouTube
            "er_base": views or None,
            **texts(p.get("caption") or b.get("caption")), "link": p.get("link") or b.get("link") or "",
        })
    return out


THREADS_FORMATS = {"TEXT_POST": "Text", "IMAGE": "Photo", "VIDEO": "Reel", "CAROUSEL_ALBUM": "Carousel",
                   "AUDIO": "Audio"}


def threads_rows(base, tz):
    """Threads posts. Replies count as comments; reposts, quotes and shares count as shares.
    Engagement rate uses views as its base (Threads has no reach per post)."""
    f = base / "Threads" / "threads_posts.csv"
    if not f.exists():
        return []
    out = []
    with open(f, encoding="utf-8", newline="") as fh:
        for d in csv.DictReader(fh):
            if not d.get("id") or not d.get("timestamp"):
                continue
            t = dt.datetime.strptime(d["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(tz)
            shares = [num(d.get(k)) for k in ("reposts", "quotes", "shares")]
            views = num(d.get("views"))
            out.append({
                "id": "TH" + d["id"], "platform": "Threads", "content": "Post",
                "format": THREADS_FORMATS.get(d.get("media_type"), "Other"),
                "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
                "weekday": t.strftime("%a"), "hour": t.hour, "time": t.strftime("%H:%M"), "views": views, "reach": views,  # no reach in the Threads API
                "likes": num(d.get("likes")), "comments": num(d.get("replies")),
                "shares": sum(v for v in shares if v is not None) if any(v is not None for v in shares) else None,
                "er_base": views or None, **texts(d.get("text")), "link": d.get("permalink") or "",
            })
    return out


def youtube_rows(base, tz):
    """Public YouTube videos and Shorts. Shorts count as Reel (short vertical video, as on the other platforms),
    longer uploads as Video. Engagement rate uses views as its base. Follows are subscribers gained from the video."""
    f = base / "YouTube" / "youtube_videos.csv"
    if not f.exists():
        return []
    out = []
    with open(f, encoding="utf-8", newline="") as fh:
        for d in csv.DictReader(fh):
            if not d.get("video_id") or not d.get("published_at"):
                continue
            if d.get("privacy") and d["privacy"] != "public":  # private and unlisted uploads stay out
                continue
            t = dt.datetime.strptime(d["published_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).astimezone(tz)
            views, minutes = num(d.get("views")), num(d.get("watch_minutes"))
            out.append({
                "id": "YT" + d["video_id"], "platform": "YouTube", "content": "Post",
                "format": "Reel" if d.get("kind") == "short" else "Video",
                "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
                "weekday": t.strftime("%a"), "hour": t.hour, "time": t.strftime("%H:%M"), "views": views, "reach": views,  # no reach in YouTube's APIs
                "likes": num(d.get("likes")), "comments": num(d.get("comments")), "shares": num(d.get("shares")),
                "follows": num(d.get("subs_gained")),
                "watch_hours": round(minutes / 60, 2) if minutes is not None else None,
                "duration_sec": num(d.get("duration_sec")), "er_base": views or None,
                "earnings_usd": num(d.get("earnings_usd")),
                **texts(d.get("title"), d.get("description")), "link": d.get("link") or "",
            })
    return out


IG_API_FORMATS = {"CAROUSEL_ALBUM": "Carousel", "IMAGE": "Photo", "VIDEO": "Reel"}


def instagram_api_rows(base, tz):
    """Rows from meta/instagram.py. Same ids as the Business Suite exports."""
    out = []
    for name, content in (("instagram_posts.csv", "Post"), ("instagram_stories.csv", "Story")):
        f = base / "Instagram" / "API" / name
        if not f.exists():
            continue
        with open(f, encoding="utf-8", newline="") as fh:
            for d in csv.DictReader(fh):
                if not d.get("id") or not d.get("timestamp"):
                    continue
                t = dt.datetime.strptime(d["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(tz)
                if content == "Story":
                    fmt = "Story"
                elif d.get("product_type") == "REELS":
                    fmt = "Reel"
                else:
                    fmt = IG_API_FORMATS.get(d.get("media_type"), "Other")
                views, reach = num(d.get("views")), num(d.get("reach"))
                out.append({
                    "id": "IG" + d["id"], "platform": "Instagram", "content": content, "format": fmt,
                    "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
                    "weekday": t.strftime("%a"), "hour": t.hour, "time": t.strftime("%H:%M"), "views": views, "reach": reach,
                    "likes": num(d.get("likes")), "comments": num(d.get("comments")), "shares": num(d.get("shares")),
                    "saves": num(d.get("saves")), "follows": num(d.get("follows")),
                    "profile_visits": num(d.get("profile_visits")), "replies": num(d.get("replies")),
                    "er_base": max([v for v in (reach, views) if v is not None], default=None),
                    **texts(d.get("caption")), "link": d.get("permalink") or "",
                })
    return out


MAX_METRICS = ["views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits", "replies",
               "watch_hours", "earnings_usd"]


FB_API_FORMATS = {"reel": "Reel", "video": "Reel", "photo": "Photo", "link": "Link"}


def facebook_api_rows(base, tz, exports):
    """Rows from meta/facebook.py, matched to export ids (post id, or the reel id in the export's link)."""
    f = base / "Facebook" / "API" / "facebook_posts.csv"
    if not f.exists():
        return []
    by_reel = {}
    for r in exports:
        if r["platform"] == "Facebook" and "/reel/" in (r.get("link") or ""):
            by_reel[r["link"].rstrip("/").split("/reel/")[1].split("/")[0]] = r["id"]
    out = []
    with open(f, encoding="utf-8", newline="") as fh:
        for d in csv.DictReader(fh):
            if not d.get("post_id") or not d.get("timestamp"):
                continue
            t = dt.datetime.strptime(d["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(tz)
            rid = "FB" + d["post_id"]
            if d.get("video_id") and d["video_id"] in by_reel:
                rid = by_reel[d["video_id"]]
            views, reach = num(d.get("views")), num(d.get("viewers"))
            out.append({
                "id": rid, "platform": "Facebook", "content": "Post", "format": FB_API_FORMATS.get(d.get("kind"), "Other"),
                "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
                "weekday": t.strftime("%a"), "hour": t.hour, "time": t.strftime("%H:%M"), "views": views, "reach": reach,
                "likes": num(d.get("reactions")), "comments": num(d.get("comments")), "shares": num(d.get("shares")),
                "link_clicks": num(d.get("clicks")), "watch_hours": num(d.get("watch_hours")),
                "earnings_usd": num(d.get("earnings_usd")),
                "er_base": max([v for v in (reach, views) if v is not None], default=None),
                **texts(d.get("caption")), "link": d.get("permalink") or "",
            })
    return out


def merge(exports, api):
    """Combine API rows with export rows for the same post.

    Everything is a lifetime count, so for each metric the larger value is kept. Meta's API
    under-reports older posts (reach, shares and follows for posts more than a couple of
    years old, and no views for old photos whose exports carried impressions), while the
    exports freeze at the day they were downloaded. Taking the larger of the two keeps the
    best figure from each; captions, links and formats come from the API.
    """
    by_id = {r["id"]: r for r in exports}
    for r in api:
        old = by_id.get(r["id"], {})
        row = {**r, **old, **{k: v for k, v in r.items() if v is not None and v != ""}}
        for k in MAX_METRICS:
            vals = [v for v in (old.get(k), r.get(k)) if isinstance(v, (int, float))]
            row[k] = max(vals) if vals else None
        if row.get("platform") in ("Instagram", "Facebook"):
            row["er_base"] = max([v for v in (row.get("reach"), row.get("views")) if v is not None], default=None)
        by_id[r["id"]] = row
    return list(by_id.values())


FOLLOWER_SOURCES = [("TikTok", "TikTok/tiktok_profile_history.csv"),
                    ("Instagram", "Instagram/API/instagram_profile_history.csv"),
                    ("Facebook", "Facebook/API/facebook_page_history.csv"),
                    ("Threads", "Threads/threads_profile_history.csv"),
                    ("YouTube", "YouTube/youtube_channel_history.csv")]


DAILY_FOLLOWER_SOURCES = [("Instagram", "Instagram/API/instagram_followers_daily.csv"),
                          ("Facebook", "Facebook/API/facebook_followers_daily.csv"),
                          ("YouTube", "YouTube/youtube_followers_daily.csv")]


def followers_history(base):
    """One row per platform per day. Your own records first (followers_manual.csv), then backfilled daily
    history; the syncs' own snapshots win on the same day."""
    by_day = {}
    manual = base / "followers_manual.csv"  # date,platform,followers[,note]: e.g. counts read from old screenshots
    if manual.exists():
        with open(manual, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                n = num(r.get("followers"))
                if n is not None and r.get("date") and r.get("platform"):
                    by_day[(r["platform"], r["date"][:10])] = {"date": r["date"][:10], "platform": r["platform"], "followers": int(n)}
    for platform, rel in DAILY_FOLLOWER_SOURCES:
        f = base / rel
        if f.exists():
            with open(f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    n = num(r.get("followers"))
                    if n is not None and r.get("date"):
                        by_day[(platform, r["date"])] = {"date": r["date"], "platform": platform, "followers": int(n)}
    for platform, rel in FOLLOWER_SOURCES:
        f = base / rel
        if not f.exists():
            continue
        with open(f, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                n = num(r.get("followers"))
                if n is None or not r.get("fetched_at"):
                    continue
                by_day[(platform, r["fetched_at"][:10])] = {
                    "date": r["fetched_at"][:10], "platform": platform, "followers": int(n)}
    return sorted(by_day.values(), key=lambda r: (r["date"], r["platform"]))


def country_overrides(base):
    """country_overrides.csv in STATS_DIR: id,country[,note]. Fixes the caption guess for single posts."""
    f = base / "country_overrides.csv"
    if not f.exists():
        return {}
    with open(f, encoding="utf-8", newline="") as fh:
        return {r["id"].strip(): r["country"].strip() for r in csv.DictReader(fh) if r.get("id") and r.get("country")}


def main():
    settings = load_settings()
    base = stats_dir(settings)
    tz = ZoneInfo(settings.get("TIMEZONE") or "Europe/Amsterdam")
    exports = meta_rows(base)
    rows = merge(exports, instagram_api_rows(base, tz) + facebook_api_rows(base, tz, exports)) + tiktok_rows(base) + threads_rows(base, tz) + youtube_rows(base, tz)
    countries.configure(settings.get("COUNTRY_KEYWORDS"))
    overrides = country_overrides(base)
    for r in rows:
        r["country"] = overrides.get(r["id"]) or countries.country_of(r.get("_text") or r.get("caption"))
    rows.sort(key=lambda r: r["date"])
    write_csv(base / "dashboard_data.csv", [{k: clean(v) for k, v in r.items()} for r in rows], COLUMNS)
    fol = followers_history(base)
    write_csv(base / "followers_history.csv", fol, ["date", "platform", "followers"])
    latest = {}
    for r in fol:
        latest[r["platform"]] = r["followers"]
    for p, n in sorted(latest.items()):
        print("%-10s followers %s" % (p, format(n, ",")))
    counts = Counter((r["platform"], r["content"]) for r in rows)
    for (p, c), n in sorted(counts.items()):
        views = sum(r["views"] or 0 for r in rows if r["platform"] == p and r["content"] == c)
        print("%-10s %-6s %5d rows  %15s views" % (p, c, n, format(int(views), ",")))
    print("Wrote %s (%d rows)" % (base / "dashboard_data.csv", len(rows)))


if __name__ == "__main__":
    main()
