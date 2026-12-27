"""Ask people for approval from any Python program or AI agent.

    from vieraugen_client import VierAugen

    va = VierAugen("http://localhost:8000", "your automation key")

    @va.requires_approval("discount_request")
    def give_discount(request_no, customer_id, customer, discount, reason):
        ...     # runs only after people have approved
"""
import functools
import inspect
import time
from urllib.parse import quote

import httpx

__all__ = ["VierAugen", "NotApproved"]


class NotApproved(Exception):
    """The action was rejected, or nobody decided in time. Do not carry it out."""

    def __init__(self, message, action=None):
        super().__init__(message)
        self.action = action


class VierAugen:
    def __init__(self, url, key, client=None):
        self.url, self.http = url.rstrip("/"), client or httpx.Client(timeout=60)
        self.headers = {"x-api-key": key}

    def _call(self, method, path, headers=None, **kw):
        r = self.http.request(method, self.url + path, headers={**self.headers, **(headers or {})}, **kw)
        r.raise_for_status()
        return r.json()

    def ask(self, workflow, item, request_key=None, callback_url=None):
        """Send an action for approval. The same request_key never creates a second approval."""
        return self._call("POST", f"/actions/{quote(workflow, safe='')}", {"Idempotency-Key": request_key} if request_key else None,
                          json={"item": item, "callback_url": callback_url})

    def status(self, action_id, wait=0):
        return self._call("GET", f"/actions/{quote(action_id, safe='')}", params={"wait": wait})

    def wait(self, action_id, timeout=3600):
        """Return the action once it is approved. Raises NotApproved if it is rejected or the time is up."""
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            a = self.status(action_id, max(0, min(30, int(left))))
            if a["may_execute"] is True:
                return a
            if a["status"] == "rejected":
                raise NotApproved("People rejected this action.", a)
            if left <= 0:
                raise NotApproved("Nobody decided in time.", a)

    def requires_approval(self, workflow, timeout=3600):
        """Decorator: the function runs only after approval, with exactly the values that were approved."""
        def wrap(function):
            signature = inspect.signature(function)
            if any(p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in signature.parameters.values()):
                raise TypeError("Name every value: *args and **kwargs could hide something from the reviewer.")

            @functools.wraps(function)
            def run(*args, **kwargs):
                values = signature.bind(*args, **kwargs)
                values.apply_defaults()
                shown = dict(values.arguments)
                if any(not isinstance(v, (str, int, float, bool, type(None))) for v in shown.values()):
                    raise TypeError("Only text, numbers and true/false can be shown to a reviewer.")
                self.wait(self.ask(workflow, shown)["id"], timeout)
                return function(**shown)
            return run
        return wrap
