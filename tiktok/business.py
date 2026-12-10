"""TikTok through TikTok API for Business: every video with reach, saves and watch time.

Optional, and an upgrade on tiktok/sync.py: it needs a TikTok Business account and an approved
app on TikTok API for Business (see the README). Without it, tiktok/sync.py still works.

    python3 tiktok/business.py login    # once: approve in the browser, paste the address back
    python3 tiktok/business.py          # every video and the follower count

Writes TikTok/tiktok_business_videos.csv and adds a row to TikTok/tiktok_profile_history.csv.
The access token lasts a day and the refresh token a year; each run renews them.
"""
import datetime as dt
import importlib.util
import json
import os
import secrets
import sys
import time
import urllib.parse
import webbrowser
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import ROOT, append_csv, load_settings, require, stats_dir, write_csv  # noqa: E402

# Reuse the HTTP and certificate handling of the personal TikTok sync.
_spec = importlib.util.spec_from_file_location("tiktok_personal", Path(__file__).with_name("sync.py"))
personal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(personal)

API = "https://business-api.tiktok.com/open_api/v1.3/"
TOKEN_FILE = ROOT / ".tokens" / "tiktok_business.json"

PROFILE_FIELDS = ["username", "display_name", "followers_count"]
VIDEO_FIELDS = ["item_id", "create_time", "caption", "share_url", "video_duration",
                "video_views", "reach", "likes", "comments", "shares", "favorites",
                "total_time_watched", "average_time_watched", "full_video_watched_rate"]
# Asked for too; if TikTok doesn't accept them, the sync carries on without them.
EXTRA_VIDEO_FIELDS = ["new_followers", "profile_views"]

VIDEO_COLUMNS = ["video_id", "published_at", "date", "year", "month", "weekday", "hour", "duration_sec",
                 "views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits",
                 "watch_hours", "avg_watch_sec", "completion_rate", "caption", "link"]
PROFILE_COLUMNS = personal.PROFILE_COLUMNS


class ApiError(Exception):
    pass


def call(method, path, token=None, params=None, data=None, soft=False):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode({k: json.dumps(v, separators=(",", ":")) if isinstance(v, list) else v for k, v in params.items()})
    headers = {"Access-Token": token} if token else {}
    resp = personal.http(method, url, data=data, headers=headers)
    if resp.get("code") not in (0, None):
        msg = "TikTok Business API %s failed: %s (code %s)" % (path, resp.get("message"), resp.get("code"))
        if resp.get("code") in (40100, 40104, 40105, 40001):  # token problems
            msg += "\nLog in again: python3 tiktok/business.py login"
        if soft:
            raise ApiError(msg)
        sys.exit(msg)
    return resp.get("data") or {}


# ---------- Tokens ----------

def save_tokens(data):
    now = int(time.time())
    saved = {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "open_id": data.get("open_id"),
        "scope": data.get("scope"),
        "expires_at": now + int(data.get("expires_in") or 86400) - 300,
        "refresh_expires_at": now + int(data.get("refresh_token_expires_in") or 365 * 86400),
    }
    if not saved["open_id"] and TOKEN_FILE.exists():
        saved["open_id"] = json.loads(TOKEN_FILE.read_text()).get("open_id")
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(saved, indent=2))
    os.chmod(TOKEN_FILE, 0o600)
    return saved


def login(s):
    require(s, "TIKTOK_BIZ_APP_ID", "TIKTOK_BIZ_SECRET", "TIKTOK_BIZ_AUTH_URL")
    if "business-api.tiktok.com/portal/auth" in s["TIKTOK_BIZ_AUTH_URL"]:
        sys.exit("TIKTOK_BIZ_AUTH_URL is your app's advertiser authorization URL (business-api.tiktok.com/portal/auth),\n"
                 "which is for ad accounts. Use the \"TikTok account holder authorization URL\" from the same app page\n"
                 "instead: it starts with https://www.tiktok.com/.")
    auth = urllib.parse.urlparse(s["TIKTOK_BIZ_AUTH_URL"])
    query = dict(urllib.parse.parse_qsl(auth.query))
    redirect = s.get("TIKTOK_BIZ_REDIRECT_URI") or query.get("redirect_uri")
    if not redirect:
        sys.exit("Can't tell the redirect address: set TIKTOK_BIZ_REDIRECT_URI in settings.env "
                 "(the TikTok account holder redirect URL on your app's page).")
    state = query.get("state") or secrets.token_urlsafe(16)
    query["state"] = state
    url = auth._replace(query=urllib.parse.urlencode(query)).geturl()
    print("\n1. Your browser will open TikTok. Log in as your TikTok Business account and allow access.")
    print("2. TikTok then sends you to %s with a code in the address bar." % redirect)
    print("3. Copy that FULL address and paste it below right away (the code expires within minutes).\n")
    print("If the browser doesn't open, visit:\n%s\n" % url)
    webbrowser.open(url)
    pasted = input("Paste the full address here: ").strip()
    back = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(pasted).query))
    code = back.get("auth_code") or back.get("code")
    if not code:
        sys.exit("No code in that address. Copy the whole address after approving, including ?code=...")
    if back.get("state") and back["state"] != state:
        sys.exit("That address belongs to a different login attempt. Run login again.")
    data = call("POST", "tt_user/oauth2/token/", data={
        "client_id": s["TIKTOK_BIZ_APP_ID"], "client_secret": s["TIKTOK_BIZ_SECRET"],
        "grant_type": "authorization_code", "auth_code": code, "redirect_uri": redirect})
    saved = save_tokens(data)
    profile = call("GET", "business/get/", saved["access_token"],
                   {"business_id": saved["open_id"], "fields": PROFILE_FIELDS})
    print("\nConnected to TikTok as @%s (%s followers)." % (profile.get("username"), profile.get("followers_count")))
    print("Access is saved in .tokens/tiktok_business.json and renews itself. Now run: python3 tiktok/business.py")


def access_token(s):
    if not TOKEN_FILE.exists():
        sys.exit("Not logged in to TikTok API for Business yet. Run: python3 tiktok/business.py login")
    tok = json.loads(TOKEN_FILE.read_text())
    if time.time() < tok.get("expires_at", 0):
        return tok
    if time.time() > tok.get("refresh_expires_at", 0):
        sys.exit("The TikTok Business login has expired (after a year). Run: python3 tiktok/business.py login")
    require(s, "TIKTOK_BIZ_APP_ID", "TIKTOK_BIZ_SECRET")
    data = call("POST", "tt_user/oauth2/refresh_token/", data={
        "client_id": s["TIKTOK_BIZ_APP_ID"], "client_secret": s["TIKTOK_BIZ_SECRET"],
        "grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
    return save_tokens(data)


# ---------- Data ----------

def fetch_videos(tok):
    try:
        return fetch_video_pages(tok, VIDEO_FIELDS + EXTRA_VIDEO_FIELDS)
    except ApiError as e:
        print("TikTok didn't accept %s (%s); continuing without them." % (", ".join(EXTRA_VIDEO_FIELDS), e))
        return fetch_video_pages(tok, VIDEO_FIELDS)


def fetch_video_pages(tok, fields):
    videos, cursor = [], None
    while True:
        params = {"business_id": tok["open_id"], "fields": fields, "max_count": 20}
        if cursor:
            params["cursor"] = cursor
        data = call("GET", "business/video/list/", tok["access_token"], params, soft=fields != VIDEO_FIELDS)
        videos += data.get("videos") or []
        if not data.get("has_more") or not data.get("cursor") or data.get("cursor") == cursor:
            return videos
        cursor = data["cursor"]
        time.sleep(0.3)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def to_row(v, tz):
    t = dt.datetime.fromtimestamp(int(v.get("create_time") or 0), tz)
    watched = num(v.get("total_time_watched"))
    rate = num(v.get("full_video_watched_rate"))
    return {
        "video_id": v.get("item_id"), "published_at": t.isoformat(),
        "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
        "weekday": t.strftime("%a"), "hour": t.hour,
        "duration_sec": num(v.get("video_duration")),
        "views": v.get("video_views"), "reach": v.get("reach"), "likes": v.get("likes"),
        "comments": v.get("comments"), "shares": v.get("shares"), "saves": v.get("favorites"),
        "follows": v.get("new_followers"), "profile_visits": v.get("profile_views"),
        "watch_hours": round(watched / 3600, 2) if watched is not None else None,
        "avg_watch_sec": num(v.get("average_time_watched")),
        "completion_rate": round(rate, 4) if rate is not None else None,
        "caption": " ".join((v.get("caption") or "").split()), "link": v.get("share_url"),
    }


def sync(s):
    out_dir = stats_dir(s) / "TikTok"
    tz = ZoneInfo(s.get("TIMEZONE") or "Europe/Amsterdam")
    tok = access_token(s)
    now = dt.datetime.now(tz)

    print("Fetching profile...")
    profile = call("GET", "business/get/", tok["access_token"], {"business_id": tok["open_id"], "fields": PROFILE_FIELDS})
    if profile.get("followers_count") is not None:
        append_csv(out_dir / "tiktok_profile_history.csv", {
            "fetched_at": now.isoformat(timespec="seconds"), "display_name": profile.get("display_name"),
            "followers": profile.get("followers_count")}, PROFILE_COLUMNS)

    print("Fetching videos...")
    rows = sorted((to_row(v, tz) for v in fetch_videos(tok)), key=lambda r: r["date"])
    write_csv(out_dir / "tiktok_business_videos.csv", rows, VIDEO_COLUMNS)

    total = lambda k: sum(int(num(r[k]) or 0) for r in rows)  # noqa: E731
    has_follows = any(r["follows"] not in (None, "") for r in rows)
    print("\nDone: %d videos, %s views, %s reached, %s saves, %s follows from videos, %s followers."
          % (len(rows), format(total("views"), ","), format(total("reach"), ","), format(total("saves"), ","),
             format(total("follows"), ",") if has_follows else "no", profile.get("followers_count", "?")))
    print("Saved to %s" % out_dir)


def main():
    s = load_settings()
    personal.SETTINGS.update(s)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sync"
    if cmd == "login":
        login(s)
    elif cmd == "sync":
        sync(s)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
