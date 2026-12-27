"""Tell the calling automation that a decision was made. Messages are signed, retried and only sent to allowed addresses."""
import hashlib
import hmac
import json
import threading
import time
from urllib.parse import urlsplit

import httpx

WAIT = (0, 5, 30, 120, 600)


def origin(url):
    try:
        u = urlsplit(url)
        port = u.port or {"https": 443, "http": 80}.get(u.scheme)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        return None
    return u.scheme, u.hostname.lower(), port


def allowed(url, origins):
    return origin(url) is not None and origin(url) in {origin(o.strip()) for o in origins if o.strip()}


def sign(secret, stamp, body):
    return hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()


class Sender:
    def __init__(self, store, secret, origins, client=None, clock=time.time):
        self.store, self.secret, self.origins, self.clock = store, secret, origins, clock
        self.http = client or httpx.Client(timeout=10, follow_redirects=False)
        self.stop = threading.Event()

    def deliver_due(self):
        for row in self.store.rows("SELECT * FROM callbacks WHERE done=0 AND next<=?", self.clock()):
            item = self.store.get(row["item_id"])
            body = json.dumps({"id": item["id"], "status": item["status"], "may_execute": item["status"] == "approved"}).encode()
            stamp, ok = str(int(self.clock())), False
            if allowed(row["url"], self.origins):
                try:
                    r = self.http.post(row["url"], content=body, headers={
                        "Content-Type": "application/json", "X-VierAugen-Time": stamp,
                        "X-VierAugen-Signature": sign(self.secret, stamp, body)})
                    ok = r.is_success
                except httpx.HTTPError:
                    pass
            tries = row["tries"] + 1
            state = 1 if ok else 2 if tries >= len(WAIT) else 0       # 1 delivered, 2 given up
            self.store.run("UPDATE callbacks SET tries=?, done=?, next=? WHERE item_id=?", tries, state,
                           self.clock() + WAIT[min(tries, len(WAIT) - 1)], row["item_id"])
            if state:
                self.store.log(self.clock(), row["item_id"], "callback delivered" if ok else "callback failed", {"tries": tries})

    def run_forever(self, pause=1):
        while not self.stop.wait(pause):
            try:
                self.deliver_due()
            except Exception as e:  # noqa: BLE001  the sender must survive a single bad delivery
                print("callback error:", type(e).__name__)
