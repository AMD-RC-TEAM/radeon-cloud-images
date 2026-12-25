"""X-CF-Signature as vf-apps-proxy sends it (video-factory-backend docs/configuration.md, external apps)."""
import hashlib
import hmac
import threading
import time

WINDOW = 60


class Verifier:
    def __init__(self, key_hex, now=time.time):
        self.key = bytes.fromhex(key_hex) if key_hex else None
        self.now = now
        self.seen = {}
        self.lock = threading.Lock()

    def check(self, method, path_with_query, headers):
        """The caller's X-CF-App-User when the call is CF's, else None. Without a key every call passes as 'local'."""
        if self.key is None:
            return headers.get("x-cf-app-user") or "local"
        try:
            ts = int(headers["x-cf-timestamp"])
            rid, user, sig = headers["x-cf-request-id"], headers["x-cf-app-user"], headers["x-cf-signature"]
        except (KeyError, ValueError):
            return None
        text = f"{method}\n{path_with_query}\n{ts}\n{rid}\n{user}"
        good = hmac.new(self.key, text.encode(), hashlib.sha256).hexdigest()
        now = self.now()
        if not hmac.compare_digest(good, sig) or abs(now - ts) > WINDOW:
            return None
        with self.lock:
            for k in [k for k, t in self.seen.items() if now - t > 2 * WINDOW]:
                del self.seen[k]
            if rid in self.seen:
                return None
            self.seen[rid] = now
        return user
