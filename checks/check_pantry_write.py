#!/usr/bin/env python3
"""M4 criterion 4, the core check of the milestone: every edit is on disk at once.

From VERIFIER.md:

    Click a quantity up in the browser, then `cat data/pantry.json` in a terminal —
    the new value is already there. checks/check_pantry_write.py automates it: start
    the server, POST an edit, read the file from disk, assert the change landed,
    restore the original.

What this is really defending is hard requirement #2: the JSON files are the only
source of truth. A server that buffered edits in memory, or a page that batched them
behind a save button, would still look correct in the browser while Claude read stale
data on disk. So every assertion here reads the file directly and never trusts the
response body.

It also covers the decided remove semantics — an item with a target is zeroed and
kept, never deleted, because running out of something is not the same as dropping it
from the reserved set.

Restores data/pantry.json byte-for-byte on the way out, including after a failure.
"""

import json
import socket
import subprocess
import sys
import time
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PANTRY = REPO / "data" / "pantry.json"
SERVE = REPO / "scripts" / "serve.py"

PROBE = "__check_pantry_write__"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(port, path, body):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def on_disk():
    """Read the file fresh. Never reuse a parsed copy — that is the whole point."""
    return json.loads(PANTRY.read_text(encoding="utf-8"))


def find(items, item_id):
    return next((i for i in items if i["id"] == item_id), None)


def wait_for_server(port, proc, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/data/pantry.json", timeout=1) as r:
                if r.status == 200:
                    return True
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(0.15)
    return False


def run(port):
    failures = []

    def check(condition, msg):
        if not condition:
            failures.append(msg)

    # --- add: the item is on disk as soon as the response is back -------------
    status, body = post(port, "pantry/add", {
        "name": PROBE, "shop": "frisco", "pack_size": 500,
        "pack_unit": "g", "qty": 1, "cel": 2,
    })
    if status != 200:
        return [f"add was rejected: {status} {body}"]

    probe_id = body["item"]["id"]
    item = find(on_disk()["items"], probe_id)
    check(item is not None, "after add: the item is not in the file")
    if item is None:
        return failures
    check(item["qty"] == 1, f"after add: qty on disk is {item['qty']}, expected 1")
    check(item["cel"] == 2, f"after add: cel on disk is {item['cel']}, expected 2")
    check(item["set"] == "sniadania",
          f"after add: a targeted item has set {item['set']!r}, expected 'sniadania'")

    # --- qty: the quantity a click would send lands immediately ---------------
    status, body = post(port, "pantry/qty", {"id": probe_id, "qty": 4})
    check(status == 200, f"qty was rejected: {status} {body}")
    item = find(on_disk()["items"], probe_id)
    check(item and item["qty"] == 4,
          f"after qty=4: file says {item and item['qty']} — the edit did not land on disk")

    # --- remove with a target: zeroed and kept, not deleted -------------------
    status, body = post(port, "pantry/remove", {"id": probe_id})
    check(status == 200, f"remove was rejected: {status} {body}")
    item = find(on_disk()["items"], probe_id)
    check(item is not None,
          "after remove: an item WITH a target was deleted; it must be kept at qty 0 "
          "so the weekly list still tops it up")
    if item is not None:
        check(item["qty"] == 0, f"after remove: qty is {item['qty']}, expected 0")
        check(item["cel"] == 2, f"after remove: cel is {item['cel']}, expected it to survive")

    # --- clearing the target then removing does delete ------------------------
    status, body = post(port, "pantry/cel", {"id": probe_id, "cel": None})
    check(status == 200, f"clearing cel was rejected: {status} {body}")
    item = find(on_disk()["items"], probe_id)
    check(item and item["cel"] is None and item["set"] is None,
          "after clearing cel: the item is still marked as part of the reserved set")

    status, body = post(port, "pantry/remove", {"id": probe_id})
    check(status == 200, f"second remove was rejected: {status} {body}")
    check(find(on_disk()["items"], probe_id) is None,
          "after remove without a target: the item is still in the file")

    # --- a rejected edit must not write ---------------------------------------
    before = PANTRY.read_bytes()
    status, body = post(port, "pantry/qty", {"id": probe_id, "qty": "seven"})
    check(status == 400, f"a non-numeric qty returned {status}, expected 400")
    check(PANTRY.read_bytes() == before,
          "a rejected edit changed the file — validation must happen before any write")

    # --- criterion 5, atomic writes leave nothing behind ---------------------
    strays = list((REPO / "data").glob("*.tmp"))
    check(not strays, f"atomic writes left temp files behind: {strays}")

    return failures


def main():
    global PANTRY
    if not SERVE.exists():
        print(f"FAIL: {SERVE} does not exist")
        return 1

    original = PANTRY.read_bytes()
    sandbox = tempfile.TemporaryDirectory(prefix='pantry-write-check-')
    PANTRY = Path(sandbox.name) / 'pantry.json'
    PANTRY.write_bytes(original)
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, str(SERVE), "--port", str(port), "--data-dir", sandbox.name],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        if not wait_for_server(port, proc):
            err = (proc.stderr.read().decode("utf-8", "replace")
                   if proc.stderr else "")
            print(f"FAIL: the server did not come up on port {port}\n{err}")
            return 1
        failures = run(port)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        # Always put the file back exactly as it was.
        sandbox.cleanup()

    if failures:
        print(f"FAIL: {len(failures)} problem(s) with pantry writes")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("OK: every pantry edit was on disk immediately; "
          "targeted items survive removal; rejected edits write nothing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
