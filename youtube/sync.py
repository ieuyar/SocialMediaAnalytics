#!/usr/bin/env python3
"""Fetch your YouTube channel's videos, Shorts, analytics and subscriber history into CSV files.

Usage (from the repo folder):
    python3 youtube/sync.py login    # once: authorise in your browser (Google sends you straight back)
    python3 youtube/sync.py          # daily: channel, every video with lifetime stats, daily subscribers

Writes into STATS_DIR/YouTube/:
    youtube_videos.csv              every video and Short: views, likes, comments, shares, watch time,
                                    average view duration, subscribers gained, earnings (if monetized)
    youtube_channel_history.csv     one row per run: subscribers, total views, video count
    youtube_followers_daily.csv     subscribers per day since the channel started (from daily gains and losses)
    youtube_earnings_daily.csv      estimated revenue per day, if the channel is monetized

Uses the YouTube Data API v3 and the YouTube Analytics API, read-only. A day's run costs a few
dozen of the 10,000 free daily quota units. Standard library only.
"""
import base64
import datetime as dt
import hashlib
import http.server
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root
from common import ROOT, append_csv, load_settings, require, stats_dir, write_csv  # noqa: E402
from meta.graph import ssl_context  # noqa: E402

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DATA_API = "https://www.googleapis.com/youtube/v3/"
ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
TOKEN_FILE = ROOT / ".tokens" / "youtube.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/yt-analytics.readonly",
          "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"]
SHORT_MAX_SEC = 180  # YouTube Shorts can be up to 3 minutes; the API has no Shorts flag


def is_short(published, dur):
    """Shorts exist since September 2020; up to 60 s until 15 Oct 2024, up to 3 minutes since."""
    day = published[:10]
    if day < "2020-09-01" or dur <= 0:
        return False
    return dur <= (SHORT_MAX_SEC if day >= "2024-10-15" else 60)

VIDEO_COLUMNS = ["video_id", "published_at", "privacy", "kind", "duration_sec", "views", "likes", "comments", "shares",
                 "watch_minutes", "avg_view_sec", "subs_gained", "subs_lost", "earnings_usd", "title", "link",
                 "fetched_at"]
CHANNEL_COLUMNS = ["fetched_at", "channel", "handle", "followers", "total_views", "video_count"]

CA = None


class ApiError(Exception):
    def __init__(self, status, body):
        self.status = status
        try:
            err = json.loads(body).get("error", {})
            msg = err.get("message") if isinstance(err, dict) else str(err)
        except ValueError:
            msg = body[:300]
        super().__init__("HTTP %s: %s" % (status, msg))


def request(url, data=None, headers=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {}, method="POST" if data is not None else "GET")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60, context=ssl_context(CA)) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace"))
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt == 3:
                sys.exit("Couldn't reach Google after 4 tries: %s" % getattr(e, "reason", e))
            time.sleep(5 * (attempt + 1))


# ---------- tokens ----------

def save_tokens(data):
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(data, indent=2))
    os.chmod(TOKEN_FILE, 0o600)


def login(s):
    require(s, "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<p style='font-family:sans-serif'>Done. You can close this tab and go back to Terminal.</p>".encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = "http://127.0.0.1:%d" % server.server_port
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": s["YOUTUBE_CLIENT_ID"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "select_account consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "include_granted_scopes": "true"})
    print("\nYour browser will open Google. Pick the Google account that owns the channel you want. If that")
    print("account has more than one channel, Google then asks which one: pick it there (e.g. Etem Visuals, @ieuyar).")
    print("Google may warn that the app isn't verified: click Advanced, then Go to ... (unsafe). It's your own app.\n")
    print("If the browser doesn't open, visit:\n%s\n" % url)
    threading.Thread(target=server.handle_request, daemon=True).start()
    webbrowser.open(url)
    for _ in range(600):
        if got:
            break
        time.sleep(0.5)
    server.server_close()
    if not got:
        sys.exit("No answer from Google within 5 minutes. Run login again.")
    if got.get("error"):
        sys.exit("Google refused: %s" % got["error"])
    if got.get("state") != state:
        sys.exit("The answer doesn't match this login attempt (state mismatch). Run login again.")
    tok = request(TOKEN_URL, data={"client_id": s["YOUTUBE_CLIENT_ID"], "client_secret": s["YOUTUBE_CLIENT_SECRET"],
                                   "code": got.get("code", ""), "code_verifier": verifier,
                                   "grant_type": "authorization_code", "redirect_uri": redirect})
    if not tok.get("refresh_token"):
        sys.exit("Google gave no refresh token. Remove the app's access at myaccount.google.com/permissions and log in again.")
    now = int(time.time())
    save_tokens({"refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
                 "expires_at": now + int(tok.get("expires_in", 3600)) - 60, "scope": tok.get("scope", "")})
    ch = channel(tok["access_token"])
    print("\nConnected to YouTube channel %s (%s)." % (ch["snippet"]["title"], ch["snippet"].get("customUrl", "")))
    if "yt-analytics-monetary" not in tok.get("scope", ""):
        print("Earnings access wasn't granted; everything else works.")


def access_token(s):
    if not TOKEN_FILE.exists():
        sys.exit("Not connected to YouTube yet. Run: python3 youtube/sync.py login")
    tok = json.loads(TOKEN_FILE.read_text())
    if int(time.time()) < int(tok.get("expires_at", 0)):
        return tok["access_token"], tok
    try:
        new = request(TOKEN_URL, data={"client_id": s["YOUTUBE_CLIENT_ID"], "client_secret": s["YOUTUBE_CLIENT_SECRET"],
                                       "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    except ApiError as e:
        sys.exit("YouTube login expired or was revoked (%s). Run: python3 youtube/sync.py login\n"
                 "If this happens every week, set the Google Cloud consent screen to 'In production'." % e)
    tok.update({"access_token": new["access_token"], "expires_at": int(time.time()) + int(new.get("expires_in", 3600)) - 60})
    save_tokens(tok)
    return tok["access_token"], tok


# ---------- API calls ----------

def api(token, path, **params):
    return request(DATA_API + path + "?" + urllib.parse.urlencode(params), headers={"Authorization": "Bearer " + token})


def report(token, **params):
    params.setdefault("ids", "channel==MINE")
    return request(ANALYTICS_API + "?" + urllib.parse.urlencode(params), headers={"Authorization": "Bearer " + token})


def rows_of(resp):
    cols = [h["name"] for h in resp.get("columnHeaders", [])]
    return [dict(zip(cols, r)) for r in resp.get("rows") or []]


def channel(token):
    items = api(token, "channels", part="snippet,statistics,contentDetails", mine="true").get("items") or []
    if not items:
        sys.exit("This Google account has no YouTube channel. Log in again and pick the channel's account.")
    return items[0]


def iso_duration(s):
    total, num = 0, ""
    for c in (s or "").replace("P", "").replace("T", ""):
        if c.isdigit():
            num += c
        else:
            total += int(num or 0) * {"D": 86400, "H": 3600, "M": 60, "S": 1}.get(c, 0)
            num = ""
    return total


def list_videos(token, uploads):
    ids, page = [], None
    while True:
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            params["pageToken"] = page
        resp = api(token, "playlistItems", **params)
        ids += [i["contentDetails"]["videoId"] for i in resp.get("items", [])]
        page = resp.get("nextPageToken")
        if not page:
            return ids


def video_details(token, ids):
    out = {}
    for i in range(0, len(ids), 50):
        resp = api(token, "videos", part="snippet,statistics,contentDetails,status", id=",".join(ids[i:i + 50]))
        out.update({v["id"]: v for v in resp.get("items", [])})
    return out


def per_video_analytics(token, start, end, metrics):
    out, index = {}, 1
    while True:
        resp = report(token, startDate=start, endDate=end, metrics=metrics, dimensions="video",
                      sort="-views" if metrics.startswith("views") else "-" + metrics.split(",")[0],
                      maxResults=200, startIndex=index)
        rows = rows_of(resp)
        out.update({r["video"]: r for r in rows})
        if len(rows) < 200:
            return out
        index += 200


# ---------- sync ----------

def main():
    global CA
    s = load_settings()
    CA = s.get("CA_BUNDLE")
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        login(s)
        return
    require(s, "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    token, tok = access_token(s)
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    now = dt.datetime.now(tz)
    stamp = now.isoformat(timespec="seconds")
    out = stats_dir(s) / "YouTube"
    out.mkdir(exist_ok=True)

    ch = channel(token)
    st = ch.get("statistics", {})
    title, handle = ch["snippet"]["title"], ch["snippet"].get("customUrl", "")
    started = ch["snippet"]["publishedAt"][:10]
    hist = out / "youtube_channel_history.csv"
    if hist.exists():  # after switching channels, keep only this channel's snapshots
        import csv
        with open(hist, encoding="utf-8", newline="") as fh:
            kept = [r for r in csv.DictReader(fh) if r.get("handle") == handle]
        write_csv(hist, kept, CHANNEL_COLUMNS)
    append_csv(hist, {
        "fetched_at": stamp, "channel": title, "handle": handle, "followers": st.get("subscriberCount"),
        "total_views": st.get("viewCount"), "video_count": st.get("videoCount")}, CHANNEL_COLUMNS)
    print("YouTube %s (%s): %s subscribers, %s videos." % (title, handle, format(int(st.get("subscriberCount", 0)), ","),
                                                           st.get("videoCount")))

    print("Listing videos...")
    ids = list_videos(token, ch["contentDetails"]["relatedPlaylists"]["uploads"])
    details = video_details(token, ids)
    today = now.date().isoformat()
    try:
        stats = per_video_analytics(token, started, today, "views,estimatedMinutesWatched,averageViewDuration,likes,"
                                                           "comments,shares,subscribersGained,subscribersLost")
    except ApiError as e:
        print("  analytics not available (%s); using public counts only." % e)
        stats = {}
    money = {}
    if "yt-analytics-monetary" in tok.get("scope", ""):
        try:
            money = per_video_analytics(token, started, today, "estimatedRevenue")
        except ApiError:
            money = {}

    rows = []
    for vid in ids:
        v = details.get(vid)
        if not v:
            continue
        dur = iso_duration(v["contentDetails"].get("duration"))
        a, m, vs = stats.get(vid, {}), money.get(vid, {}), v.get("statistics", {})
        num = lambda x: None if x in (None, "") else float(x)
        views = max([x for x in (num(vs.get("viewCount")), num(a.get("views"))) if x is not None], default=None)
        short = is_short(v["snippet"]["publishedAt"], dur)
        rows.append({
            "video_id": vid, "published_at": v["snippet"]["publishedAt"],
            "privacy": (v.get("status") or {}).get("privacyStatus"),
            "kind": "short" if short else "video", "duration_sec": dur,
            "views": views, "likes": max([x for x in (num(vs.get("likeCount")), num(a.get("likes"))) if x is not None], default=None),
            "comments": max([x for x in (num(vs.get("commentCount")), num(a.get("comments"))) if x is not None], default=None),
            "shares": num(a.get("shares")), "watch_minutes": num(a.get("estimatedMinutesWatched")),
            "avg_view_sec": num(a.get("averageViewDuration")), "subs_gained": num(a.get("subscribersGained")),
            "subs_lost": num(a.get("subscribersLost")), "earnings_usd": num(m.get("estimatedRevenue")),
            "title": " ".join((v["snippet"].get("title") or "").split()),
            "link": ("https://www.youtube.com/shorts/%s" if short else "https://www.youtube.com/watch?v=%s") % vid,
            "fetched_at": stamp,
        })
    write_csv(out / "youtube_videos.csv", rows, VIDEO_COLUMNS)
    public = [r for r in rows if r["privacy"] == "public"]
    shorts = sum(1 for r in public if r["kind"] == "short")
    print("Videos: %d public (%d Shorts, %d long), %s lifetime views; %d private or unlisted kept in the file only."
          % (len(public), shorts, len(public) - shorts, format(int(sum(r["views"] or 0 for r in public)), ","),
             len(rows) - len(public)))

    # Subscribers per day since the channel started: running total of daily gains minus losses.
    try:
        days = rows_of(report(token, startDate=started, endDate=today, metrics="subscribersGained,subscribersLost",
                              dimensions="day", sort="day"))
        total, daily = 0, []
        for d in days:
            total += int(d.get("subscribersGained") or 0) - int(d.get("subscribersLost") or 0)
            daily.append({"date": d["day"], "followers": total})
        if daily:
            write_csv(out / "youtube_followers_daily.csv", daily, ["date", "followers"])
            print("Subscriber history: %d days (%s to %s), %s at the end." % (len(daily), daily[0]["date"],
                                                                             daily[-1]["date"], format(total, ",")))
    except ApiError as e:
        print("  subscriber history not available (%s)" % e)

    if money or "yt-analytics-monetary" in tok.get("scope", ""):
        try:
            earn = rows_of(report(token, startDate=started, endDate=today, metrics="estimatedRevenue",
                                  dimensions="day", sort="day"))
            if earn:
                write_csv(out / "youtube_earnings_daily.csv",
                          [{"date": d["day"], "earnings_usd": d.get("estimatedRevenue")} for d in earn],
                          ["date", "earnings_usd"])
                print("Earnings: $%.2f in total." % sum(float(d.get("estimatedRevenue") or 0) for d in earn))
        except ApiError as e:
            print("  earnings not available (%s); fine if the channel isn't monetized." % e)
    print("Saved to %s" % out)


if __name__ == "__main__":
    main()
