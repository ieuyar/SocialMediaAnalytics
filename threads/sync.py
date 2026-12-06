#!/usr/bin/env python3
"""Fetch your Threads posts, their insights and your follower count into CSV files.

Usage (from the repo folder):
    python3 threads/sync.py login    # once: authorise the app in your browser
    python3 threads/sync.py          # daily: followers, new posts, insights for recent posts
    python3 threads/sync.py --full   # refresh insights for every post

Writes into STATS_DIR/Threads/:
    threads_posts.csv               every post with lifetime views, likes, replies, reposts, quotes, shares
    threads_profile_history.csv     one row per run: followers
    threads_views_daily.csv         profile views per day, for the last 2 years

The access token lasts 60 days and is refreshed automatically on every run (at most once a day),
so it never expires while the daily schedule runs. Standard library only.
"""
import datetime as dt
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root
from common import ROOT, append_csv, load_settings, require, stats_dir, write_csv  # noqa: E402
from meta.graph import Graph, GraphError, RateLimited, ssl_context  # noqa: E402

API = "https://graph.threads.net/v1.0/"
AUTH_URL = "https://threads.net/oauth/authorize"
TOKEN_FILE = ROOT / ".tokens" / "threads.json"
SCOPES = "threads_basic,threads_manage_insights"

POST_COLUMNS = ["id", "timestamp", "media_type", "is_quote_post", "views", "likes", "replies", "reposts",
                "quotes", "shares", "text", "permalink", "insights_at"]
PROFILE_COLUMNS = ["fetched_at", "username", "followers"]
POST_METRIC_SETS = [["views", "likes", "replies", "reposts", "quotes", "shares"],
                    ["views", "likes", "replies", "reposts", "quotes"]]


# ---------- tokens ----------

def post_form(url, data, ca_bundle):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=ssl_context(ca_bundle)) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        sys.exit("Threads refused the token request (HTTP %s): %s" % (e.code, body[:400]))


def save_tokens(data):
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(data, indent=2))
    os.chmod(TOKEN_FILE, 0o600)


def load_tokens():
    if not TOKEN_FILE.exists():
        sys.exit("Not connected to Threads yet. Run: python3 threads/sync.py login")
    return json.loads(TOKEN_FILE.read_text())


def long_lived(g, short_token, secret):
    g.token = short_token
    resp = g.get("access_token", grant_type="th_exchange_token", client_secret=secret)
    return resp["access_token"], int(resp.get("expires_in", 0))


def login(s):
    require(s, "THREADS_APP_ID", "THREADS_APP_SECRET")
    redirect = s.get("THREADS_REDIRECT_URI") or s.get("TIKTOK_REDIRECT_URI") or "https://etemvisuals.com/"
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": s["THREADS_APP_ID"], "redirect_uri": redirect, "scope": SCOPES,
        "response_type": "code", "state": state})
    print("\n1. Your browser will open Threads. Log in as your account and allow access.")
    print("2. Threads then sends you to %s with a code in the address bar." % redirect)
    print("3. Copy that FULL address and paste it below.\n")
    print("If the browser doesn't open, visit:\n%s\n" % url)
    webbrowser.open(url)
    pasted = input("Paste the full address here: ").strip()
    query = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
    if "error" in query:
        sys.exit("Threads refused: %s %s" % (query.get("error"), query.get("error_description")))
    if query.get("state", [""])[0] != state:
        sys.exit("The address doesn't match this login attempt (state mismatch). Run login again.")
    code = query.get("code", [""])[0].split("#")[0]
    if not code:
        sys.exit("No code found in that address. Make sure you copied the whole URL.")
    short = post_form(API + "oauth/access_token", {
        "client_id": s["THREADS_APP_ID"], "client_secret": s["THREADS_APP_SECRET"], "code": code,
        "grant_type": "authorization_code", "redirect_uri": redirect}, s.get("CA_BUNDLE"))
    g = Graph(None, ca_bundle=s.get("CA_BUNDLE"))
    g.base = API
    token, expires = long_lived(g, short["access_token"], s["THREADS_APP_SECRET"])
    now = int(time.time())
    save_tokens({"access_token": token, "user_id": str(short.get("user_id") or ""),
                 "expires_at": now + expires, "refreshed_at": now})
    g.token = token
    me = g.get("me", fields="id,username")
    print("\nConnected to Threads as @%s. Token valid for %d days and refreshed on every daily run."
          % (me.get("username"), expires // 86400))


def refresh_if_due(g, tok):
    """Long-lived tokens can be refreshed once they're a day old; each refresh gives 60 more days."""
    now = int(time.time())
    if now - int(tok.get("refreshed_at", 0)) < 86400:
        return tok
    if now >= int(tok.get("expires_at", 0)):
        sys.exit("The Threads token has expired. Run: python3 threads/sync.py login")
    try:
        resp = g.get("refresh_access_token", grant_type="th_refresh_token")
    except GraphError as e:
        print("  couldn't refresh the Threads token (%s); it stays valid until %s."
              % (e, dt.datetime.fromtimestamp(tok["expires_at"]).date()))
        return tok
    tok.update({"access_token": resp["access_token"], "expires_at": now + int(resp.get("expires_in", 0)),
                "refreshed_at": now})
    save_tokens(tok)
    g.token = tok["access_token"]
    return tok


# ---------- sync ----------

def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def metric_values(resp):
    out = {}
    for item in resp.get("data", []):
        if item.get("total_value"):
            out[item["name"]] = item["total_value"].get("value")
        elif item.get("values"):
            out[item["name"]] = item["values"][-1].get("value")
    return out


def read_existing(path, key="id"):
    if not path.exists():
        return {}
    import csv
    with open(path, encoding="utf-8", newline="") as fh:
        return {r[key]: r for r in csv.DictReader(fh)}


def profile(g, out_dir, now):
    me = g.get("me", fields="id,username")
    vals = metric_values(g.get("me/threads_insights", metric="followers_count"))
    followers = num(vals.get("followers_count"))
    append_csv(out_dir / "threads_profile_history.csv",
               {"fetched_at": now.isoformat(timespec="seconds"), "username": me.get("username"),
                "followers": int(followers) if followers is not None else None}, PROFILE_COLUMNS)
    print("Threads @%s has %s followers." % (me.get("username"), format(int(followers or 0), ",")))


def posts_sync(g, out_dir, now, full, refresh_days):
    fields = "id,media_type,text,timestamp,permalink,is_quote_post"
    posts = [p for p in g.paged("me/threads", fields=fields, limit=100) if p.get("media_type") != "REPOST_FACADE"]
    print("  %d posts" % len(posts))
    path = out_dir / "threads_posts.csv"
    existing = read_existing(path)
    cutoff = now - dt.timedelta(days=refresh_days)
    stamp = now.isoformat(timespec="seconds")
    rows, refreshed, stopped = [], 0, None
    for p in posts:
        old = existing.get(p["id"], {})
        row = {k: old.get(k) for k in POST_COLUMNS}
        row.update({"id": p["id"], "timestamp": p.get("timestamp"), "media_type": p.get("media_type"),
                    "is_quote_post": p.get("is_quote_post"), "text": " ".join((p.get("text") or "").split()),
                    "permalink": p.get("permalink")})
        ts = dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if not stopped and (full or not old.get("insights_at") or ts >= cutoff):
            for metrics in POST_METRIC_SETS:
                try:
                    vals = metric_values(g.get("%s/insights" % p["id"], metric=",".join(metrics)))
                    for k in metrics:
                        row[k] = num(vals.get(k))
                    row["insights_at"] = stamp
                    refreshed += 1
                    break
                except RateLimited as e:
                    stopped = str(e)
                    break
                except GraphError as e:
                    if metrics is POST_METRIC_SETS[-1]:
                        print("  skipped insights for %s: %s" % (p["id"], e))
            if refreshed and refreshed % 50 == 0:
                print("  insights for %d posts..." % refreshed)
        rows.append(row)
    write_csv(path, rows, POST_COLUMNS)
    views = sum(num(r.get("views")) or 0 for r in rows)
    print("Posts: %d (%d refreshed), %s lifetime views." % (len(rows), refreshed, format(int(views), ",")))
    if stopped:
        print("Stopped early: %s The next run continues." % stopped)


def views_daily(g, out_dir):
    """Profile-level views per day, for the last 2 years (all Threads keeps)."""
    path = out_dir / "threads_views_daily.csv"
    daily = read_existing(path, key="date")
    today = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - dt.timedelta(days=728)  # Threads keeps the last 2 years
    if daily:
        start = max(start, dt.datetime.strptime(max(daily), "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
                    - dt.timedelta(days=3))
    window = start
    while window < today:
        end = min(window + dt.timedelta(days=90), today)
        try:
            resp = g.get("me/threads_insights", metric="views",
                         since=int(window.timestamp()), until=int(end.timestamp()))
        except GraphError as e:
            print("  daily views not available (%s)" % e)
            break
        for item in resp.get("data", []):
            for v in item.get("values", []):
                if v.get("end_time") and v.get("value") is not None:
                    day = v["end_time"][:10]
                    daily[day] = {"date": day, "views": v["value"]}
        window = end
    if daily:
        write_csv(path, sorted(daily.values(), key=lambda r: r["date"]), ["date", "views"])


def main():
    s = load_settings()
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        login(s)
        return
    tok = load_tokens()
    g = Graph(tok["access_token"], ca_bundle=s.get("CA_BUNDLE"))
    g.base = API
    tok = refresh_if_due(g, tok)
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    now = dt.datetime.now(tz)
    out_dir = stats_dir(s) / "Threads"
    out_dir.mkdir(exist_ok=True)
    try:
        profile(g, out_dir, now)
        print("Listing posts...")
        posts_sync(g, out_dir, now, "--full" in sys.argv, int(s.get("THREADS_REFRESH_DAYS") or 60))
        views_daily(g, out_dir)
    except RateLimited as e:
        print("Stopped early: %s" % e)
    print("API calls: %d. Saved to %s" % (g.calls, out_dir))


if __name__ == "__main__":
    main()
