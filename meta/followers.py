#!/usr/bin/env python3
"""Daily follower history for Instagram and the Facebook Page, as far back as Meta allows.

Usage:
    python3 meta/followers.py

Instagram: Meta shares new followers per day for about the last 30 days. Working back from
today's count gives an approximate daily total (approximate because unfollows aren't in
that metric). Each daily run adds the newest days, so the series keeps growing.

Facebook: the Page's daily follower total, fetched in 90-day windows going back up to
two years on the first run, then only new days.

Writes:
    STATS_DIR/Instagram/API/instagram_followers_daily.csv   date, followers, new_followers
    STATS_DIR/Facebook/API/facebook_followers_daily.csv     date, followers
"""
import csv
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import load_settings, stats_dir, write_csv  # noqa: E402
from meta.graph import Graph, GraphError, load_tokens  # noqa: E402

FB_METRICS = ["page_follows", "page_fans"]  # tried in order; Meta has renamed Page metrics over time


def read_daily(path):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["date"]: r for r in csv.DictReader(fh)}


def day_of(end_time):
    # Meta's end_time marks the end of the day (midnight Pacific); the day itself is the date before.
    t = dt.datetime.strptime(end_time[:19], "%Y-%m-%dT%H:%M:%S")
    return (t - dt.timedelta(hours=12)).strftime("%Y-%m-%d")


def instagram(g, tok, out_dir):
    ig = tok.get("ig_user_id")
    if not ig:
        print("Instagram: no account linked, skipping.")
        return
    now = g.get(ig, fields="followers_count")["followers_count"]
    until = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    since = until - dt.timedelta(days=29)
    try:
        resp = g.get("%s/insights" % ig, metric="follower_count", period="day",
                     since=int(since.timestamp()), until=int(until.timestamp()))
    except GraphError as e:
        print("Instagram: daily follower history not available (%s)." % e)
        return
    values = []
    for item in resp.get("data", []):
        for v in item.get("values", []):
            if v.get("end_time") and v.get("value") is not None:
                values.append((day_of(v["end_time"]), int(v["value"])))
    values.sort()
    if not values:
        print("Instagram: Meta returned no daily follower data.")
        return
    path = out_dir / "Instagram" / "API" / "instagram_followers_daily.csv"
    daily = read_daily(path)
    # Work back from today's total: followers at the end of day D = now minus gains after D.
    running = now
    rebuilt = {}
    for day, gained in reversed(values):
        rebuilt[day] = {"date": day, "followers": running, "new_followers": gained}
        running -= gained
    daily.update(rebuilt)
    write_csv(path, sorted(daily.values(), key=lambda r: r["date"]), ["date", "followers", "new_followers"])
    print("Instagram: %d days of follower history (%s to %s), %s followers now."
          % (len(daily), min(daily), max(daily), format(now, ",")))


def facebook(g, tok, out_dir):
    path = out_dir / "Facebook" / "API" / "facebook_followers_daily.csv"
    daily = read_daily(path)
    today = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - dt.timedelta(days=730)
    if daily:
        start = max(start, dt.datetime.strptime(max(daily), "%Y-%m-%d").replace(tzinfo=dt.timezone.utc) - dt.timedelta(days=3))
    for metric in FB_METRICS:
        got, failed = 0, None
        window = start
        while window < today:
            end = min(window + dt.timedelta(days=90), today)
            try:
                resp = g.get("%s/insights" % tok["page_id"], metric=metric, period="day",
                             since=int(window.timestamp()), until=int(end.timestamp()))
            except GraphError as e:
                failed = e
                break
            for item in resp.get("data", []):
                for v in item.get("values", []):
                    if v.get("end_time") and isinstance(v.get("value"), (int, float)):
                        daily[day_of(v["end_time"])] = {"date": day_of(v["end_time"]), "followers": int(v["value"])}
                        got += 1
            window = end
        if got:
            write_csv(path, sorted(daily.values(), key=lambda r: r["date"]), ["date", "followers"])
            print("Facebook: %d days of follower history (%s to %s), using %s." % (len(daily), min(daily), max(daily), metric))
            return
        print("Facebook: %s gave no data%s; trying the next metric." % (metric, " (%s)" % failed if failed else ""))
    print("Facebook: no daily follower history available from Meta. The daily snapshot still records it from today.")


def main():
    s = load_settings()
    tok = load_tokens()
    g = Graph(tok["page_token"], s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    out_dir = stats_dir(s)
    instagram(g, tok, out_dir)
    facebook(g, tok, out_dir)


if __name__ == "__main__":
    main()
