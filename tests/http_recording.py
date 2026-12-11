"""Record and replay the app's web traffic, so reader tests run without the network.

All requests go through requests.request() inside jobalert/adapters/http.py, so recording
and replay patch that one function. A recording is a list of exchanges:
    {"request": {method, url, params, json, data}, "response": {status, url, headers, body, body_b64}}
"""
import base64
import gzip
import json
from contextlib import contextmanager
from unittest import mock

import requests

from jobalert.adapters import http


def _key(method, url, kwargs):
    return json.dumps({"method": method.upper(), "url": url, "params": kwargs.get("params"),
                       "json": kwargs.get("json"), "data": kwargs.get("data")}, sort_keys=True, default=str)


def _response(saved):
    r = requests.models.Response()
    r.status_code = saved["status"]
    r.url = saved["url"]
    r.headers.update(saved.get("headers") or {})
    r._content = base64.b64decode(saved["body_b64"]) if saved.get("body_b64") else saved["body"].encode("utf-8")
    r.encoding = "utf-8"
    return r


@contextmanager
def recording(exchanges):
    """Pass live requests through, appending each exchange to `exchanges`."""
    real = requests.request

    def record(method, url, **kwargs):
        r = real(method, url, **kwargs)
        try:
            body, b64 = r.content.decode("utf-8"), None
        except UnicodeDecodeError:
            body, b64 = None, base64.b64encode(r.content).decode()
        exchanges.append({"key": _key(method, url, kwargs),
                          "response": {"status": r.status_code, "url": r.url, "body": body, "body_b64": b64,
                                       "headers": {k: v for k, v in r.headers.items()
                                                   if k.lower() in ("content-type", "retry-after")}}})
        return r
    with mock.patch.object(http.requests, "request", record):
        yield


@contextmanager
def replaying(exchanges):
    """Answer requests from saved exchanges (in order for repeats); unknown requests fail the test."""
    queues = {}
    for e in exchanges:
        queues.setdefault(e["key"], []).append(e["response"])

    def replay(method, url, **kwargs):
        k = _key(method, url, kwargs)
        if not queues.get(k):
            raise AssertionError(f"request not in the recording: {method} {url} {kwargs.get('params') or ''}")
        saved = queues[k].pop(0) if len(queues[k]) > 1 else queues[k][0]
        return _response(saved)
    with mock.patch.object(http.requests, "request", replay):
        yield


def save(path, data):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(data, f)


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)
