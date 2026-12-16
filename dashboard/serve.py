"""Serve the dashboard on this computer, reading the CSVs straight from STATS_DIR.

    python3 dashboard/serve.py            # http://localhost:8000, opens your browser
    python3 dashboard/serve.py --port 8050
    python3 dashboard/serve.py --lan      # also reachable from your phone on the same Wi-Fi
    python3 dashboard/serve.py --no-browser
    python3 dashboard/serve.py --demo     # made-up sample data, no setup needed

Only the dashboard's own files and the two CSVs it reads are served; nothing else in
the repo or in your stats folder is reachable. Stop it with Ctrl+C.
"""
import argparse
import errno
import time
import json
import http.server
import socket
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from common import load_settings, stats_dir  # noqa: E402
import demo  # noqa: E402

BUSY_ERRNOS = {errno.EDEADLK, errno.EAGAIN, errno.EBUSY, errno.EINTR, errno.ETIMEDOUT}
last_good = {}  # path -> bytes of the last successful read

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/dash.js": ("dash.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/vendor/d3.min.js": ("vendor/d3.min.js", "text/javascript; charset=utf-8"),
}
ICONS = HERE / "icons"
ICON_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}
PLATFORMS = ["instagram", "facebook", "tiktok", "threads", "youtube"]


def find_icons():
    """Optional platform icons you add yourself: dashboard/icons/instagram.svg (or .png, .webp), and so on."""
    found = {}
    for p in PLATFORMS:
        for ext in ICON_TYPES:
            if (ICONS / (p + ext)).is_file():
                found[p + ext] = p
                break
    return found


DATA = {
    "/data/dashboard_data.csv": "dashboard_data.csv",
    "/data/followers_history.csv": "followers_history.csv",
}


DEMO_BANNER = ('<div class="sv-demo">Sample data: every number and caption here is made up. '
               'Run <code>python3 dashboard/serve.py</code> without <code>--demo</code> to see your own.</div>')


def make_handler(data_dir, demo_data=None, info=None):
    icons = find_icons()
    info = dict(info or {}, icons={p: "icons/" + f for f, p in icons.items()})

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?", 1)[0].split("#", 1)[0]
            if path in STATIC:
                name, ctype = STATIC[path]
                if demo_data and name == "index.html":
                    page = (HERE / name).read_text(encoding="utf-8").replace('<div class="sv">', '<div class="sv">' + DEMO_BANNER, 1)
                    return self.send_bytes(page.encode("utf-8"), ctype)
                return self.send_file(HERE / name, ctype)
            if path in DATA:
                if demo_data:
                    return self.send_bytes(demo_data[DATA[path]], "text/csv; charset=utf-8")
                return self.send_file(data_dir / DATA[path], "text/csv; charset=utf-8")
            if path.startswith("/icons/"):
                name = path[len("/icons/"):]
                if name in icons:
                    return self.send_file(ICONS / name, ICON_TYPES[Path(name).suffix.lower()])
                return self.send_error(404)
            if path == "/data/info.json":
                return self.send_bytes(json.dumps(info).encode("utf-8"), "application/json")
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            self.send_error(404)

        def send_file(self, file, ctype):
            body, err = None, None
            for attempt in range(12):
                try:
                    body = file.read_bytes()
                    break
                except FileNotFoundError:
                    return self.send_error(404, "%s not found" % file.name)
                except OSError as e:
                    # Google Drive for desktop answers "Resource deadlock avoided" (and similar) for a moment
                    # while it downloads a newer copy of the file: wait and try again.
                    err = e
                    if e.errno not in BUSY_ERRNOS:
                        break
                    time.sleep(0.5 + attempt * 0.25)
            if body is None:
                if file in last_good:  # show the copy we read last time rather than an error
                    return self.send_bytes(last_good[file], ctype)
                # Otherwise typically macOS refusing Terminal access to a Google Drive folder.
                return self.send_error(500, "Can't read %s: %s" % (file.name, err.strerror))
            last_good[file] = body
            self.send_bytes(body, ctype)

        def send_bytes(self, body, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_request(self, code="-", size="-"):
            if str(code)[:1] in "45":  # only print problems, not every request
                super().log_request(code, size)

    return Handler


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="Serve the analytics dashboard locally.")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--lan", action="store_true", help="also listen on your local network (e.g. to open it on your phone)")
    ap.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    ap.add_argument("--demo", action="store_true", help="show made-up sample data instead of yours (no settings needed)")
    args = ap.parse_args()

    demo_data = None
    if args.demo:
        posts, followers = demo.generate()
        demo_data = {"dashboard_data.csv": posts, "followers_history.csv": followers}
        data_dir = None
        info = {"name": "Demo Creator", "handle": "democreator", "demo": True}
    else:
        settings = load_settings()
        data_dir = stats_dir(settings)
        info = {"name": settings.get("DASHBOARD_NAME", ""), "handle": settings.get("DASHBOARD_HANDLE", "").lstrip("@"), "demo": False}
        missing = [n for n in DATA.values() if not (data_dir / n).exists()]
        if missing:
            print("Not found in %s: %s" % (data_dir, ", ".join(missing)))
            print("Run ./run_sync.sh (or python3 build_dashboard_data.py) first, or try --demo.\n")

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    try:
        server = http.server.ThreadingHTTPServer((host, args.port), make_handler(data_dir, demo_data, info))
    except OSError as e:
        sys.exit("Can't use port %d (%s). Try --port 8050." % (args.port, e.strerror))

    url = "http://localhost:%d/" % args.port
    print("Dashboard: %s" % url)
    if args.lan:
        ip = lan_ip()
        if ip:
            print("On your phone (same Wi-Fi): http://%s:%d/" % (ip, args.port))
        print("Anyone on this network can open it while it runs. Leave out --lan to keep it on this computer only.")
    print("Showing made-up sample data." if args.demo else "Reading data from %s" % data_dir)
    print("Reload the page after a sync to see new numbers. Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
