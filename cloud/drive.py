#!/usr/bin/env python3
"""Copy the stats folder between Google Drive and a local folder, so the sync can run in the cloud.

Usage (from the repo folder):
    python3 cloud/drive.py login         # once, on your computer: lets this app read and write your Drive
    python3 cloud/drive.py pull DIR      # download every CSV in the Drive stats folder into DIR
    python3 cloud/drive.py push DIR      # upload the CSVs in DIR that are new or changed since the pull

The Drive folder is DRIVE_FOLDER_ID from settings.env, or else the folder named DRIVE_FOLDER
(default "Social Media Statistics") at the top of My Drive. Nothing in Drive is ever deleted.

Uses the Google client you made for YouTube (YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET); turn on
the Google Drive API in that Google Cloud project first. Standard library only.
"""
import base64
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
import uuid
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root
from common import ROOT, load_settings, require  # noqa: E402
from meta.graph import ssl_context  # noqa: E402

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3/"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive"  # the files already in the folder weren't made by this app
TOKEN_FILE = ROOT / ".tokens" / "drive.json"
FOLDER_MIME = "application/vnd.google-apps.folder"
MANIFEST = ".drive-manifest.json"  # written into DIR by pull: path -> (file id, md5)
CA = None


class ApiError(Exception):
    pass


def call(url, method="GET", body=None, headers=None, form=None):
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        headers = dict(headers or {}, **{"Content-Type": "application/x-www-form-urlencoded"})
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120, context=ssl_context(CA)) as resp:
                raw = resp.read()
                return raw if resp.headers.get_content_type() != "application/json" else json.loads(raw or b"{}")
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            raise ApiError("HTTP %s on %s: %s" % (e.code, url.split("?")[0], text[:300]))
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt == 4:
                raise ApiError("Couldn't reach Google: %s" % getattr(e, "reason", e))
            time.sleep(5 * (attempt + 1))


# ---------- login and tokens ----------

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
        "client_id": s["YOUTUBE_CLIENT_ID"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "select_account consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print("\nYour browser will open Google. Pick the account whose Drive holds the stats folder.")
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
    tok = call(TOKEN_URL, "POST", form={"client_id": s["YOUTUBE_CLIENT_ID"], "client_secret": s["YOUTUBE_CLIENT_SECRET"],
                                        "code": got.get("code", ""), "code_verifier": verifier,
                                        "grant_type": "authorization_code", "redirect_uri": redirect})
    if not tok.get("refresh_token"):
        sys.exit("Google gave no refresh token. Remove the app's access at myaccount.google.com/permissions and log in again.")
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps({"refresh_token": tok["refresh_token"]}, indent=2))
    os.chmod(TOKEN_FILE, 0o600)
    folder = find_folder(s, tok["access_token"])
    print("Connected. Stats folder in Drive: %s (id %s)." % (folder["name"], folder["id"]))


def access_token(s):
    if not TOKEN_FILE.exists():
        sys.exit("Not connected to Google Drive yet. Run: python3 cloud/drive.py login")
    refresh = json.loads(TOKEN_FILE.read_text())["refresh_token"]
    try:
        tok = call(TOKEN_URL, "POST", form={"client_id": s["YOUTUBE_CLIENT_ID"], "client_secret": s["YOUTUBE_CLIENT_SECRET"],
                                            "refresh_token": refresh, "grant_type": "refresh_token"})
    except ApiError as e:
        sys.exit("Google Drive access was refused (%s). Run on your computer: python3 cloud/drive.py login, "
                 "then: ./cloud/setup.sh tokens" % e)
    return tok["access_token"]


# ---------- Drive ----------

def auth(token):
    return {"Authorization": "Bearer " + token}


def children(token, folder_id):
    out, page = [], None
    while True:
        q = {"q": "'%s' in parents and trashed = false" % folder_id, "pageSize": 1000,
             "fields": "nextPageToken, files(id, name, mimeType, md5Checksum)"}
        if page:
            q["pageToken"] = page
        resp = call(API + "files?" + urllib.parse.urlencode(q), headers=auth(token))
        out += resp.get("files", [])
        page = resp.get("nextPageToken")
        if not page:
            return out


def find_folder(s, token):
    if s.get("DRIVE_FOLDER_ID"):
        return call(API + "files/%s?fields=id,name" % s["DRIVE_FOLDER_ID"], headers=auth(token))
    name = s.get("DRIVE_FOLDER") or "Social Media Statistics"
    q = {"q": "name = '%s' and mimeType = '%s' and 'root' in parents and trashed = false" % (name.replace("'", "\\'"), FOLDER_MIME),
         "fields": "files(id, name)"}
    found = call(API + "files?" + urllib.parse.urlencode(q), headers=auth(token)).get("files", [])
    if not found:
        sys.exit("No folder named %r at the top of My Drive. Set DRIVE_FOLDER or DRIVE_FOLDER_ID in settings.env." % name)
    if len(found) > 1:
        print("More than one folder named %r; using the first. Set DRIVE_FOLDER_ID to choose." % name)
    return found[0]


def walk(token, folder_id, prefix=""):
    """Yield (relative path, file) for every file, and remember folder ids by path."""
    for f in children(token, folder_id):
        rel = prefix + f["name"]
        if f["mimeType"] == FOLDER_MIME:
            yield rel + "/", f
            yield from walk(token, f["id"], rel + "/")
        else:
            yield rel, f


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def pull(s, dest):
    token = access_token(s)
    root = find_folder(s, token)
    dest.mkdir(parents=True, exist_ok=True)
    manifest = {"root": root["id"], "folders": {"": root["id"]}, "files": {}}
    n = 0
    for rel, f in walk(token, root["id"]):
        if rel.endswith("/"):
            manifest["folders"][rel.rstrip("/")] = f["id"]
            continue
        if not rel.lower().endswith(".csv") or "md5Checksum" not in f:
            continue  # only the CSVs matter; Google Docs and pictures stay where they are
        if rel in manifest["files"]:
            print("  two files at %s in Drive; using the first" % rel)
            continue
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(call(API + "files/%s?alt=media" % f["id"], headers=auth(token)))
        manifest["files"][rel] = [f["id"], f["md5Checksum"]]
        n += 1
    (dest / MANIFEST).write_text(json.dumps(manifest, indent=1))
    print("Pulled %d CSV files from Drive folder %s." % (n, root["name"]))


def ensure_folder(token, manifest, rel):
    if rel in manifest["folders"]:
        return manifest["folders"][rel]
    parent = ensure_folder(token, manifest, rel.rsplit("/", 1)[0] if "/" in rel else "")
    meta = {"name": rel.rsplit("/", 1)[-1], "mimeType": FOLDER_MIME, "parents": [parent]}
    made = call(API + "files?fields=id", "POST", json.dumps(meta).encode(),
                dict(auth(token), **{"Content-Type": "application/json"}))
    manifest["folders"][rel] = made["id"]
    return made["id"]


def push(s, src):
    token = access_token(s)
    manifest = json.loads((src / MANIFEST).read_text())
    changed = new = 0
    for path in sorted(src.rglob("*.csv")):
        rel = path.relative_to(src).as_posix()
        known = manifest["files"].get(rel)
        if known and known[1] == md5(path):
            continue
        data = path.read_bytes()
        if known:
            call(UPLOAD + "/%s?uploadType=media&fields=id" % known[0], "PATCH", data, dict(auth(token), **{"Content-Type": "text/csv"}))
            changed += 1
        else:
            parent = ensure_folder(token, manifest, rel.rsplit("/", 1)[0] if "/" in rel else "")
            boundary = uuid.uuid4().hex
            meta = json.dumps({"name": path.name, "parents": [parent]})
            body = ("--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n%s\r\n--%s\r\nContent-Type: text/csv\r\n\r\n"
                    % (boundary, meta, boundary)).encode() + data + ("\r\n--%s--\r\n" % boundary).encode()
            made = call(UPLOAD + "?uploadType=multipart&fields=id", "POST", body,
                        dict(auth(token), **{"Content-Type": "multipart/related; boundary=" + boundary}))
            manifest["files"][rel] = [made["id"], ""]
            new += 1
    print("Pushed to Drive: %d changed, %d new CSV files." % (changed, new))


def main():
    global CA
    s = load_settings()
    CA = s.get("CA_BUNDLE")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "login":
        login(s)
    elif cmd in ("pull", "push") and len(sys.argv) > 2:
        (pull if cmd == "pull" else push)(s, Path(sys.argv[2]).expanduser())
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main()
    except ApiError as e:
        sys.exit("Google Drive: %s" % e)
