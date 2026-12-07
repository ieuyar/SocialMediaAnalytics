"""Small Meta Graph API client shared by the Instagram and Facebook syncs. Standard library only."""
import json
import os
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root, for common.py
from common import ROOT  # noqa: E402

TOKEN_FILE = ROOT / ".tokens" / "meta.json"
DEFAULT_VERSION = "v26.0"


class GraphError(Exception):
    def __init__(self, err):
        self.err = err or {}
        self.code = self.err.get("code")
        super().__init__("%s (code %s)" % (self.err.get("message", "Graph API error"), self.code))


class RateLimited(Exception):
    pass


_CTX = None


def ssl_context(ca_bundle=None):
    """Trust the macOS keychain too (python.org Python doesn't), plus certifi or CA_BUNDLE."""
    global _CTX
    if _CTX:
        return _CTX
    ctx = ssl.create_default_context()
    if ca_bundle:
        ctx.load_verify_locations(cafile=os.path.expanduser(ca_bundle))
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:
        pass
    if sys.platform == "darwin":
        pem = ""
        for kc in ["/System/Library/Keychains/SystemRootCertificates.keychain", "/Library/Keychains/System.keychain",
                   os.path.expanduser("~/Library/Keychains/login.keychain-db")]:
            if os.path.exists(kc):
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
    _CTX = ctx
    return ctx


class Graph:
    """GET-only client. Watches Meta's usage headers and stops before hitting a rate limit."""

    def __init__(self, token, version=None, ca_bundle=None, pause=0.25, max_usage=75):
        self.token = token
        self.base = "https://graph.facebook.com/%s/" % (version or DEFAULT_VERSION)
        self.ca_bundle = ca_bundle
        self.pause = pause
        self.max_usage = max_usage
        self.calls = 0
        self.usage = 0

    def _track_usage(self, headers):
        peak = 0
        for name in ("x-app-usage", "x-business-use-case-usage", "x-page-usage"):
            raw = headers.get(name)
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            blocks = []
            if isinstance(data, dict) and any(isinstance(v, list) for v in data.values()):
                for v in data.values():
                    blocks.extend(v if isinstance(v, list) else [])
            else:
                blocks.append(data)
            for b in blocks:
                for k in ("call_count", "total_time", "total_cputime"):
                    try:
                        peak = max(peak, int(b.get(k, 0)))
                    except (TypeError, ValueError):
                        pass
        self.usage = peak
        if peak >= self.max_usage:
            raise RateLimited("Meta API usage at %d%% of the limit; stopping early to stay safe." % peak)

    def get(self, path, **params):
        if path.startswith("http"):
            url = path  # a paging.next URL already carries its parameters and token
        else:
            params["access_token"] = self.token
            url = self.base + path.lstrip("/") + "?" + urllib.parse.urlencode(params)
        time.sleep(self.pause)
        for attempt in range(4):  # network hiccups (connection reset, timeout): wait and try again
            try:
                return self._fetch(url)
            except (ConnectionError, TimeoutError, urllib.error.URLError) as e:
                if isinstance(e, urllib.error.HTTPError) or attempt == 3 or isinstance(
                        getattr(e, "reason", None), ssl.SSLCertVerificationError):
                    return self._fetch(url, final=True)
                time.sleep(5 * (attempt + 1))

    def _fetch(self, url, final=False):
        self.calls += 1
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=60, context=ssl_context(self.ca_bundle)) as resp:
                self._track_usage(resp.headers)
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            self._track_usage(e.headers)
            body = e.read().decode(errors="replace")
            try:
                err = json.loads(body).get("error", {})
            except ValueError:
                err = {"message": body[:300], "code": e.code}
            if err.get("code") in (4, 17, 32, 613, 80001, 80002):
                raise RateLimited("Meta says the rate limit is reached (code %s). Try again later." % err.get("code"))
            raise GraphError(err)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLCertVerificationError):
                sys.exit("Couldn't verify Meta's certificate (%s). See Troubleshooting in the README (CA_BUNDLE)." % reason)
            if not final:
                raise
            sys.exit("Couldn't reach Meta after 4 tries: %s" % reason)

    def paged(self, path, max_pages=200, **params):
        resp = self.get(path, **params)
        for _ in range(max_pages):
            for item in resp.get("data", []):
                yield item
            nxt = (resp.get("paging") or {}).get("next")
            if not nxt:
                return
            resp = self.get(nxt)


def load_tokens():
    if not TOKEN_FILE.exists():
        sys.exit("Not connected to Meta yet. Run: python3 meta/login.py")
    return json.loads(TOKEN_FILE.read_text())


def save_tokens(data):
    TOKEN_FILE.parent.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(data, indent=2))
    os.chmod(TOKEN_FILE, 0o600)
