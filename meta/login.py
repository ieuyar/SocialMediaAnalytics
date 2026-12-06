#!/usr/bin/env python3
"""Connect the Meta app to your Facebook Page and Instagram account (run once).

1. In Graph API Explorer (developers.facebook.com/tools/explorer), pick your app, choose
   "Get User Access Token", tick the permissions listed in the README, and Generate.
2. Run:  python3 meta/login.py   and paste that token when asked (input is hidden).

The script swaps it for a long-lived token, then for your Page's token, which doesn't
expire as long as you stay an admin of the Page and don't remove the app.
Saved in .tokens/meta.json (git-ignored).
"""
import datetime as dt
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import load_settings, require  # noqa: E402
from meta.graph import Graph, GraphError, save_tokens  # noqa: E402


def main():
    s = load_settings()
    require(s, "META_APP_ID", "META_APP_SECRET")
    print(__doc__)
    short = getpass.getpass("Paste the User Access Token from Graph API Explorer (hidden): ").strip()
    if not short:
        sys.exit("No token entered.")

    g = Graph(short, s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    try:
        long = g.get("oauth/access_token", grant_type="fb_exchange_token", client_id=s["META_APP_ID"],
                     client_secret=s["META_APP_SECRET"], fb_exchange_token=short)
    except GraphError as e:
        sys.exit("Couldn't exchange the token: %s\nGenerate a fresh one in Graph API Explorer and try again." % e)
    user_token = long["access_token"]

    g = Graph(user_token, s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    pages = list(g.paged("me/accounts", fields="id,name,access_token,instagram_business_account{id,username}"))
    if not pages:
        sys.exit("No Facebook Pages found. Make sure you ticked pages_show_list and chose your Page when approving.")

    wanted = s.get("META_PAGE_ID")
    page = next((p for p in pages if p["id"] == wanted), None) if wanted else None
    if not page:
        with_ig = [p for p in pages if p.get("instagram_business_account")]
        if len(pages) > 1 and not wanted:
            print("Pages found:")
            for p in pages:
                ig = (p.get("instagram_business_account") or {}).get("username")
                print("  %s  %s%s" % (p["id"], p["name"], "  (Instagram: @%s)" % ig if ig else ""))
        page = (with_ig or pages)[0]
    ig = page.get("instagram_business_account") or {}

    expiry = "unknown"
    try:
        app_token = "%s|%s" % (s["META_APP_ID"], s["META_APP_SECRET"])
        info = Graph(app_token, s.get("META_API_VERSION"), s.get("CA_BUNDLE")).get(
            "debug_token", input_token=page["access_token"]).get("data", {})
        exp = info.get("expires_at", 0)
        expiry = "never" if not exp else dt.datetime.fromtimestamp(exp).strftime("%Y-%m-%d")
        scopes = ", ".join(info.get("scopes", []))
    except GraphError:
        scopes = "?"

    save_tokens({
        "page_id": page["id"], "page_name": page["name"], "page_token": page["access_token"],
        "ig_user_id": ig.get("id"), "ig_username": ig.get("username"),
        "user_token": user_token, "saved_at": dt.datetime.now().isoformat(timespec="seconds"),
    })
    print("\nConnected.")
    print("  Facebook Page: %s (%s)" % (page["name"], page["id"]))
    print("  Instagram:     %s" % ("@%s (%s)" % (ig.get("username"), ig.get("id")) if ig else "not linked to this Page"))
    print("  Page token expires: %s" % expiry)
    print("  Permissions: %s" % scopes)
    print("\nNow run: python3 meta/instagram.py")


if __name__ == "__main__":
    main()
