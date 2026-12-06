#!/usr/bin/env python3
"""Connect the Meta app to your Facebook Page and Instagram account (run once).

Recommended: a system-user token (never expires). In Meta Business Suite, go to
Settings, then Users, then System users: add one, assign it your Page, Instagram
account and this app, then "Generate new token" with expiry "Never" and the
permissions listed in the README.

Also accepted: a User Access Token from Graph API Explorer (swapped for a long-lived one).

Run:  python3 meta/login.py   and paste the token when asked (input is hidden).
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
    short = getpass.getpass("Paste the token (hidden as you type): ").strip()
    if not short:
        sys.exit("No token entered.")

    app_token = "%s|%s" % (s["META_APP_ID"], s["META_APP_SECRET"])
    app = Graph(app_token, s.get("META_API_VERSION"), s.get("CA_BUNDLE"))

    def describe(token):
        try:
            return app.get("debug_token", input_token=token).get("data", {})
        except GraphError:
            return {}

    info = describe(short)
    if info and not info.get("is_valid", True):
        sys.exit("Meta says this token isn't valid: %s" % (info.get("error") or {}).get("message", ""))
    token_type = info.get("type", "")
    if token_type == "SYSTEM_USER" or (info and not info.get("expires_at")):
        user_token = short  # system-user tokens don't expire, nothing to swap
    else:
        try:
            long = app.get("oauth/access_token", grant_type="fb_exchange_token", client_id=s["META_APP_ID"],
                           client_secret=s["META_APP_SECRET"], fb_exchange_token=short)
            user_token = long["access_token"]
        except GraphError as e:
            sys.exit("Couldn't exchange the token: %s\nGenerate a fresh one and try again." % e)

    g = Graph(user_token, s.get("META_API_VERSION"), s.get("CA_BUNDLE"))
    fields = "id,name,access_token,instagram_business_account{id,username}"
    pages = []
    try:
        pages = list(g.paged("me/accounts", fields=fields))
    except GraphError:
        pass
    if not pages and s.get("META_PAGE_ID"):
        try:
            pages = [g.get(s["META_PAGE_ID"], fields=fields)]
        except GraphError as e:
            sys.exit("Couldn't read Page %s: %s" % (s["META_PAGE_ID"], e))
    if not pages:
        sys.exit("No Facebook Pages found for this token. Assign your Page to the system user (or tick\n"
                 "pages_show_list when generating), or put your Page's ID in settings.env as META_PAGE_ID.")

    wanted = s.get("META_PAGE_ID")
    page = next((p for p in pages if p["id"] == wanted), None) if wanted else None
    if not page:
        with_ig = [p for p in pages if p.get("instagram_business_account")]
        if len(pages) > 1 and not wanted:
            print("Pages found:")
            for p in pages:
                ig = (p.get("instagram_business_account") or {}).get("username")
                print("  %s  %s%s" % (p["id"], p.get("name"), "  (Instagram: @%s)" % ig if ig else ""))
        page = (with_ig or pages)[0]
    ig = page.get("instagram_business_account") or {}

    final = page.get("access_token") or user_token
    info = describe(final)
    exp = info.get("expires_at", None)
    expiry = "unknown" if exp is None else ("never" if not exp else dt.datetime.fromtimestamp(exp).strftime("%Y-%m-%d"))
    scopes = ", ".join(info.get("scopes", [])) or "?"

    save_tokens({
        "page_id": page["id"], "page_name": page.get("name"), "page_token": final,
        "ig_user_id": ig.get("id"), "ig_username": ig.get("username"),
        "user_token": user_token, "token_type": token_type or "USER", "saved_at": dt.datetime.now().isoformat(timespec="seconds"),
    })
    print("\nConnected.")
    print("  Facebook Page: %s (%s)" % (page.get("name"), page["id"]))
    print("  Instagram:     %s" % ("@%s (%s)" % (ig.get("username"), ig.get("id")) if ig else "not linked to this Page"))
    print("  Page token expires: %s" % expiry)
    print("  Permissions: %s" % scopes)
    print("\nNow run: python3 meta/instagram.py")


if __name__ == "__main__":
    main()
