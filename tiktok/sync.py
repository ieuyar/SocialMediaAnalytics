#!/usr/bin/env python3
"""Fetch every video on your TikTok account, with its statistics, into CSV files.

Usage (from the repo folder):
    python3 tiktok/sync.py login    # once: authorise the app in your browser
    python3 tiktok/sync.py          # any time: pull all videos and profile stats

Writes into STATS_DIR/TikTok/:
    tiktok_videos.csv               every video with its current lifetime stats
    tiktok_profile_history.csv      one row per run: followers, likes, video count
    history/videos_YYYY-MM-DD.csv   a dated copy of tiktok_videos.csv, to track growth

Standard library only (Python 3.9+).
"""
import datetime as dt
import json
import os
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root, for common.py
from common import ROOT, append_csv, load_settings, require, stats_dir, write_csv

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
USER_URL = "https://open.tiktokapis.com/v2/user/info/"
VIDEO_LIST_URL = "https://open.tiktokapis.com/v2/video/list/"

TOKEN_FILE = ROOT / ".tokens" / "tiktok.json"

# username needs the extra user.info.profile scope, so it's left out
USER_FIELDS = ["open_id", "display_name", "follower_count", "following_count", "likes_count", "video_count"]
VIDEO_FIELDS = ["id", "create_time", "title", "video_description", "duration", "share_url",
                "view_count", "like_count", "comment_count", "share_count"]

VIDEO_COLUMNS = ["video_id", "published_at", "date", "year", "month", "weekday", "hour", "duration_sec",
                 "views", "likes", "comments", "shares", "caption", "link"]
PROFILE_COLUMNS = ["fetched_at", "display_name", "followers", "following", "total_likes", "video_count"]


# ---------- HTTP ----------

_SSL_CONTEXT = None


def ssl_context():
    """Trust the same certificates as the rest of the Mac.

    Python from python.org ships without access to the macOS keychain, so a certificate that
    a VPN, antivirus or network filter adds to the chain fails verification. We add the
    certificates from the system keychains (and certifi or CA_BUNDLE, if present).
    Verification stays on.
    """
    global _SSL_CONTEXT
    if _SSL_CONTEXT is not None:
        return _SSL_CONTEXT
    ctx = ssl.create_default_context()
    extra = os.environ.get("CA_BUNDLE") or SETTINGS.get("CA_BUNDLE")
    if extra:
        ctx.load_verify_locations(cafile=os.path.expanduser(extra))
    try:
        import certifi  # optional
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:
        pass
    if sys.platform == "darwin":
        keychains = ["/System/Library/Keychains/SystemRootCertificates.keychain",
                     "/Library/Keychains/System.keychain",
                     os.path.expanduser("~/Library/Keychains/login.keychain-db")]
        pem = ""
        for kc in keychains:
            if not os.path.exists(kc):
                continue
            try:
                pem += subprocess.run(["security", "find-certificate", "-a", "-p", kc],
                                      capture_output=True, text=True, timeout=30).stdout
            except Exception:
                pass
        if pem:
            with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as fh:
                fh.write(pem)
            try:
                ctx.load_verify_locations(cafile=fh.name)
            except ssl.SSLError:
                pass
            finally:
                os.unlink(fh.name)
    _SSL_CONTEXT = ctx
    return ctx


def http(method, url, data=None, headers=None, form=False):
    headers = dict(headers or {})
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60, context=ssl_context()) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            return json.loads(text)
        except ValueError:
            sys.exit("TikTok returned HTTP %s: %s" % (e.code, text[:500]))
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
            sys.exit(
                "Couldn't verify TikTok's certificate: %s\n"
                "Something on this network (VPN, antivirus web shield, company proxy) is inspecting HTTPS.\n"
                "Try: run '/Applications/Python 3.13/Install Certificates.command', or turn off that\n"
                "HTTPS scanning, or put its root certificate (PEM) path in settings.env as CA_BUNDLE=..."
                % e.reason)
        sys.exit("Couldn't reach TikTok: %s" % e.reason)


class ApiError(Exception):
    pass


def check_api(resp, what, fatal=True):
    err = resp.get("error") or {}
    if isinstance(err, dict) and err.get("code") not in (None, "", "ok"):
        msg = "%s failed: %s (%s)" % (what, err.get("code"), err.get("message"))
        if not fatal:
            raise ApiError(msg)
        sys.exit(msg)
    if "error" in resp and isinstance(resp["error"], str):  # token endpoint style
        sys.exit("%s failed: %s (%s)" % (what, resp.get("error"), resp.get("error_description")))
    return resp


# ---------- Tokens ----------

def save_tokens(tok):
    now = int(time.time())
    data = {
        "open_id": tok.get("open_id"),
        "scope": tok.get("scope"),
        "access_token": tok["access_token"],
        "access_expires_at": now + int(tok.get("expires_in", 0)) - 120,
        "refresh_token": tok["refresh_token"],
        "refresh_expires_at": now + int(tok.get("refresh_expires_in", 0)),
    }
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(data, indent=2))
    os.chmod(TOKEN_FILE, 0o600)
    return data


def login(settings):
    require(settings, "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REDIRECT_URI")
    state = secrets.token_urlsafe(16)
    params = {
        "client_key": settings["TIKTOK_CLIENT_KEY"],
        "response_type": "code",
        "scope": settings.get("TIKTOK_SCOPES") or "user.info.basic,user.info.stats,video.list",
        "redirect_uri": settings["TIKTOK_REDIRECT_URI"],
        "state": state,
    }
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    print("\n1. Your browser will open TikTok's login. Log in as your account and approve.")
    print("2. TikTok then sends you to %s with a code in the address bar." % settings["TIKTOK_REDIRECT_URI"])
    print("3. Copy that FULL address from the browser and paste it below.\n")
    print("If the browser doesn't open, visit:\n%s\n" % url)
    webbrowser.open(url)
    pasted = input("Paste the full address here: ").strip()
    query = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
    if "error" in query:
        sys.exit("TikTok refused: %s %s" % (query.get("error"), query.get("error_description")))
    if query.get("state", [""])[0] != state:
        sys.exit("The address doesn't match this login attempt (state mismatch). Run login again.")
    code = query.get("code", [""])[0]
    if not code:
        sys.exit("No code found in that address. Make sure you copied the whole URL.")
    tok = check_api(http("POST", TOKEN_URL, form=True, data={
        "client_key": settings["TIKTOK_CLIENT_KEY"],
        "client_secret": settings["TIKTOK_CLIENT_SECRET"],
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": settings["TIKTOK_REDIRECT_URI"],
    }), "Token exchange")
    data = save_tokens(tok)
    print("\nLogged in. Granted scopes: %s" % data["scope"])
    print("Access is saved in .tokens/tiktok.json and renews automatically. Now run: python3 tiktok/sync.py")


def access_token(settings):
    if not TOKEN_FILE.exists():
        sys.exit("Not logged in yet. Run: python3 tiktok/sync.py login")
    data = json.loads(TOKEN_FILE.read_text())
    now = time.time()
    if now < data.get("access_expires_at", 0):
        return data["access_token"]
    if data.get("refresh_expires_at") and now > data["refresh_expires_at"]:
        sys.exit("Your saved TikTok login has expired. Run: python3 tiktok/sync.py login")
    require(settings, "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET")
    tok = check_api(http("POST", TOKEN_URL, form=True, data={
        "client_key": settings["TIKTOK_CLIENT_KEY"],
        "client_secret": settings["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": data["refresh_token"],
    }), "Token refresh")
    return save_tokens(tok)["access_token"]


# ---------- Data ----------

def fetch_profile(token):
    url = USER_URL + "?fields=" + ",".join(USER_FIELDS)
    try:
        resp = check_api(http("GET", url, headers={"Authorization": "Bearer " + token}), "Profile", fatal=False)
    except ApiError as e:
        print("  Skipping profile stats: %s" % e)
        return {}
    return (resp.get("data") or {}).get("user") or {}


def fetch_videos(token):
    url = VIDEO_LIST_URL + "?fields=" + ",".join(VIDEO_FIELDS)
    videos, cursor, page = [], None, 0
    while True:
        body = {"max_count": 20}
        if cursor is not None:
            body["cursor"] = cursor
        resp = check_api(http("POST", url, data=body, headers={"Authorization": "Bearer " + token}), "Video list")
        data = resp.get("data") or {}
        batch = data.get("videos") or []
        videos.extend(batch)
        page += 1
        print("  page %d: %d videos (total %d)" % (page, len(batch), len(videos)))
        if not data.get("has_more") or not batch:
            break
        cursor = data.get("cursor")
        time.sleep(0.5)
    return videos


def to_row(v, tz):
    t = dt.datetime.fromtimestamp(int(v.get("create_time", 0)), tz)
    caption = " ".join((v.get("video_description") or v.get("title") or "").split())
    return {
        "video_id": v.get("id"),
        "published_at": t.isoformat(),
        "date": t.strftime("%Y-%m-%d"), "year": t.strftime("%Y"), "month": t.strftime("%m"),
        "weekday": t.strftime("%a"), "hour": t.hour,
        "duration_sec": v.get("duration"),
        "views": v.get("view_count"), "likes": v.get("like_count"),
        "comments": v.get("comment_count"), "shares": v.get("share_count"),
        "caption": caption, "link": v.get("share_url"),
    }


def sync(settings):
    out_dir = stats_dir(settings) / "TikTok"
    tz = ZoneInfo(settings.get("TIMEZONE") or "Europe/Amsterdam")
    token = access_token(settings)

    print("Fetching profile...")
    user = fetch_profile(token)
    now = dt.datetime.now(tz)
    if user:
        append_csv(out_dir / "tiktok_profile_history.csv", {
            "fetched_at": now.isoformat(timespec="seconds"),
            "display_name": user.get("display_name"),
            "followers": user.get("follower_count"), "following": user.get("following_count"),
            "total_likes": user.get("likes_count"), "video_count": user.get("video_count"),
        }, PROFILE_COLUMNS)

    print("Fetching videos...")
    rows = sorted((to_row(v, tz) for v in fetch_videos(token)), key=lambda r: r["date"])
    write_csv(out_dir / "tiktok_videos.csv", rows, VIDEO_COLUMNS)
    write_csv(out_dir / "history" / ("videos_%s.csv" % now.strftime("%Y-%m-%d")), rows, VIDEO_COLUMNS)

    total = sum(int(r["views"] or 0) for r in rows)
    print("\nDone: %d videos, %s lifetime views, %s followers." % (len(rows), format(total, ","), user.get("follower_count", "?")))
    if user.get("video_count") and len(rows) < int(user["video_count"]):
        print("Note: TikTok reports %s videos but returned %d. The API only lists public videos."
              % (user["video_count"], len(rows)))
    print("Saved to %s" % out_dir)


SETTINGS = {}


def main():
    settings = load_settings()
    SETTINGS.update(settings)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sync"
    if cmd == "login":
        login(settings)
    elif cmd == "sync":
        sync(settings)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
