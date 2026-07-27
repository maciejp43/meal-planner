#!/usr/bin/env python3
"""The local read/write server. Start it, open localhost, everything works.

    python3 scripts/serve.py            # http://localhost:8000/site/menu.html

Serves the repo root as static files, so pages under site/ read data/*.json over
plain HTTP with no endpoint at all, and adds a small write API under /api/ for
the edits a page needs to make.

Two rules shape everything here:

* **Writes are atomic.** Every write goes to a temp file in the same directory,
  is fsynced, then renamed over the target. A killed process leaves either the
  old file or the new one, never a truncated one.
* **There is no session and no cache.** Each request reads the file fresh and
  each write lands before the response is sent. The page holds no state, so
  Claude sees an edit on its next file read with no export step.

Stdlib only, per the project's constraints.
"""

import argparse
import json
import os
import re
import tempfile
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pantry_ops
import plan as planner

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"

PACK_UNITS = {"g", "ml", "szt"}
SHOPS = {"frisco", "kuchnie_swiata", None}
MAX_BODY = 256 * 1024

class ApiError(Exception):
    """A bad request. The message is shown to the user, so keep it plain."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- file access

def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    """Write atomically: temp file in the same dir, fsync, rename over target."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# id generation lives in pantry_ops, which record-cart also uses — one slug function,
# so a product added by hand and the same product recorded from a cart get one id.
slugify = pantry_ops.slugify
unique_id = pantry_ops.unique_id


# ---------------------------------------------------------------- validation

def as_int(value, field, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(f"{field} must be a whole number, got {value!r}")
    if minimum is not None and value < minimum:
        raise ApiError(f"{field} must be at least {minimum}, got {value}")
    return value


def as_number(value, field, minimum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(f"{field} must be a number, got {value!r}")
    if minimum is not None and value <= minimum:
        raise ApiError(f"{field} must be greater than {minimum}, got {value}")
    return value


def require(body, field):
    if field not in body:
        raise ApiError(f"missing field: {field}")
    return body[field]


def find_item(pantry, item_id):
    for item in pantry["items"]:
        if item["id"] == item_id:
            return item
    raise ApiError(f"no pantry item with id {item_id!r}", 404)


# ---------------------------------------------------------------- pantry API

def load_pantry():
    return read_json(DATA / "pantry.json")


def save_pantry(pantry):
    pantry["updated_at"] = date.today().isoformat()
    write_json(DATA / "pantry.json", pantry)


def pantry_add(body):
    """Add an item. Nothing is guessed: pack size and unit must be supplied."""
    name = str(require(body, "name")).strip()
    if not name:
        raise ApiError("name must not be empty")

    shop = body.get("shop")
    if shop not in SHOPS:
        raise ApiError(f"shop must be frisco, kuchnie_swiata or null, got {shop!r}")

    pack_unit = require(body, "pack_unit")
    if pack_unit not in PACK_UNITS:
        raise ApiError(f"pack_unit must be one of {sorted(PACK_UNITS)}, got {pack_unit!r}")

    pack_size = as_number(require(body, "pack_size"), "pack_size", minimum=0)
    qty = as_int(body.get("qty", 0), "qty", minimum=0)

    # A target marks the reserved breakfast/dinner set. No target means the item
    # was recorded from a cart and is only rebought when a plan needs it.
    cel = body.get("cel")
    if cel is not None:
        cel = as_int(cel, "cel", minimum=1)

    pantry = load_pantry()
    taken = {i["id"] for i in pantry["items"]}
    item = {
        "id": unique_id(slugify(name), taken),
        "name": name,
        "shop": shop,
        "pack_size": pack_size,
        "pack_unit": pack_unit,
        "qty": qty,
        "cel": cel,
        "set": "sniadania" if cel is not None else None,
        "bought_against": body.get("bought_against"),
        "added_at": date.today().isoformat(),
    }
    pantry["items"].append(item)
    save_pantry(pantry)
    return {"item": item}


def pantry_qty(body):
    item_id = require(body, "id")
    qty = as_int(require(body, "qty"), "qty", minimum=0)
    pantry = load_pantry()
    find_item(pantry, item_id)["qty"] = qty
    save_pantry(pantry)
    return {"id": item_id, "qty": qty}


def pantry_cel(body):
    """Set or clear a target. Clearing it drops the item out of the reserved set."""
    item_id = require(body, "id")
    cel = require(body, "cel")
    if cel is not None:
        cel = as_int(cel, "cel", minimum=1)

    pantry = load_pantry()
    item = find_item(pantry, item_id)
    item["cel"] = cel
    item["set"] = "sniadania" if cel is not None else None
    save_pantry(pantry)
    return {"id": item_id, "cel": cel, "set": item["set"]}


def pantry_remove(body):
    """Remove an item — but running out is not the same as dropping it.

    An item with a target stays, at qty 0, so next week's list still tops it up.
    Dropping it for good means clearing its target first, then removing it.
    """
    item_id = require(body, "id")
    pantry = load_pantry()
    item = find_item(pantry, item_id)

    if item["cel"] is not None:
        item["qty"] = 0
        save_pantry(pantry)
        return {"id": item_id, "action": "zeroed", "qty": 0}

    pantry["items"] = [i for i in pantry["items"] if i["id"] != item_id]
    save_pantry(pantry)
    return {"id": item_id, "action": "deleted"}


# ---------------------------------------------------------------- plan API

def _build_and_save(dish_ids, plan_date):
    """Shared by generate and swap. plan.py owns every rule; this only plumbs."""
    menu = read_json(DATA / "menu.json")
    pantry = load_pantry()
    history = planner.load_history(exclude_date=plan_date)
    try:
        plan = planner.build_plan(menu, pantry, history, plan_date, dish_ids)
    except planner.PlanError as e:
        # A refusal to plan is a legitimate answer, not a server fault: the menu
        # cannot satisfy the nutrition gate and the user needs to hear that.
        raise ApiError(str(e)) from None
    planner.save_plan(plan)
    return {"plan": plan}


def plan_generate(body):
    return _build_and_save(None, body.get("date") or date.today().isoformat())


def plan_dishes(body):
    """Force the three dishes. This is how a swap is applied."""
    dish_ids = require(body, "dishes")
    if not isinstance(dish_ids, list) or not all(isinstance(i, str) for i in dish_ids):
        raise ApiError("dishes must be a list of dish ids")
    return _build_and_save(dish_ids, body.get("date") or date.today().isoformat())


# ---------------------------------------------------------------- cook API

# Deliberately absent: an endpoint for record-cart. Committing a cart into the
# pantry is a user-triggered step that must never be reachable by a stray click
# from the plan page — it runs from `/record-cart` or the CLI, nowhere else.

def cook_read():
    path = DATA / "cooked.json"
    return read_json(path) if path.exists() else {"updated_at": None, "events": []}


def cook_dish_route(body):
    dish_id = require(body, "dish_id")
    today = body.get("date") or date.today().isoformat()

    menu = read_json(DATA / "menu.json")
    dish = next((d for d in menu["dishes"] if d["id"] == dish_id), None)
    if dish is None:
        raise ApiError(f"no dish with id {dish_id!r}", 404)

    cooked = cook_read()
    plan_date = None
    if (DATA / "plan.json").exists():
        plan_date = read_json(DATA / "plan.json").get("date")

    pantry, event = pantry_ops.cook_dish(
        load_pantry(), dish, today, plan_date, {e["id"] for e in cooked["events"]})

    write_json(DATA / "pantry.json", pantry)
    cooked["events"].append(event)
    cooked["updated_at"] = today
    write_json(DATA / "cooked.json", cooked)
    return {"event": event}


def cook_undo_route(body):
    event_id = require(body, "event_id")
    cooked = cook_read()
    event = next((e for e in cooked["events"] if e["id"] == event_id), None)
    if event is None:
        raise ApiError(f"no cook event with id {event_id!r}", 404)
    try:
        pantry = pantry_ops.undo_cook(load_pantry(), event)
    except pantry_ops.CookError as e:
        raise ApiError(str(e)) from None

    write_json(DATA / "pantry.json", pantry)
    cooked["events"] = [e for e in cooked["events"] if e["id"] != event_id]
    cooked["updated_at"] = date.today().isoformat()
    write_json(DATA / "cooked.json", cooked)
    return {"undone": event_id}


ROUTES = {
    "/api/pantry/add": pantry_add,
    "/api/pantry/qty": pantry_qty,
    "/api/pantry/cel": pantry_cel,
    "/api/pantry/remove": pantry_remove,
    "/api/plan/generate": plan_generate,
    "/api/plan/dishes": plan_dishes,
    "/api/cook": cook_dish_route,
    "/api/cook/undo": cook_undo_route,
}


# ---------------------------------------------------------------- http

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(REPO), **kw)

    def end_headers(self):
        # The data files change under the browser constantly. A cached copy would
        # show a stale pantry and make a write look like it silently failed.
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def do_POST(self):
        handler = ROUTES.get(self.path)
        if handler is None:
            self.send_json({"error": f"no such endpoint: {self.path}"}, 404)
            return
        try:
            body = self.read_body()
            self.send_json(handler(body), 200)
        except ApiError as e:
            self.send_json({"error": str(e)}, e.status)
        except Exception as e:                            # noqa: BLE001
            self.log_error("%s: %s", type(e).__name__, e)
            self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError("empty request body")
        if length > MAX_BODY:
            raise ApiError("request body too large", 413)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ApiError(f"body is not valid JSON: {e}") from None
        if not isinstance(body, dict):
            raise ApiError("body must be a JSON object")
        return body

    def send_json(self, payload, status):
        blob = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def log_message(self, fmt, *args):
        if self.command != "GET":                # GETs are just static file noise
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1",
                    help="loopback by default; this server has no auth")
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"serving {REPO} at http://{args.host}:{args.port}/site/menu.html")
    print("pantry:                 "
          f"http://{args.host}:{args.port}/site/pantry.html")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
