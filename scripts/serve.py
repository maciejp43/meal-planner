#!/usr/bin/env python3
"""Local server for the meal planner site + pantry storage.
Run:  python3 scripts/serve.py   then open http://localhost:8000/
Serves the site/ folder and exposes:
  GET  /api/pantry  -> data/pantry.json
  POST /api/pantry  -> overwrites data/pantry.json (the site autosaves here)
"""
import http.server, socketserver, json, os, datetime, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import plan as planner
SITE = os.path.join(ROOT, "site")
PANTRY = os.path.join(ROOT, "data", "pantry.json")
PORT = int(os.environ.get("PORT", "8000"))

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=SITE, **k)

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/pantry":
            try:
                with open(PANTRY, encoding="utf-8") as f:
                    self._json(json.load(f))
            except FileNotFoundError:
                self._json({"items": [], "category_order": []})
            return
        if self.path.split("?")[0] == "/api/plan":
            try:
                with open(os.path.join(ROOT, "data", "plan.json"), encoding="utf-8") as f:
                    self._json(json.load(f))
            except FileNotFoundError:
                self._json({}, 404)
            return
        super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] == "/api/pantry":
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n)
            try:
                obj = json.loads(raw)
                obj["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                tmp = PANTRY + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(obj, f, ensure_ascii=False, indent=2)
                os.replace(tmp, PANTRY)  # atomic write
                self._json({"ok": True, "updated_at": obj["updated_at"]})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)
            return
        if self.path.split("?")[0] == "/api/plan":
            n = int(self.headers.get("Content-Length", 0))
            try:
                req = json.loads(self.rfile.read(n))
                plan = planner.make_plan(req.get("dish_ids", []))
                self._json({"ok": True, "plan": plan})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)
            return
        if self.path.split("?")[0] == "/api/cook":
            n = int(self.headers.get("Content-Length", 0))
            try:
                req = json.loads(self.rfile.read(n))
                res = planner.cook_dish(req["dish_id"], bool(req.get("undo")))
                self._json({"ok": True, **res})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)
            return
        self.send_error(404)

    def log_message(self, *a):
        pass  # quiet

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    with Server(("127.0.0.1", PORT), Handler) as httpd:
        print(f"Meal Planner running:  http://localhost:{PORT}/")
        print(f"  Menu:      http://localhost:{PORT}/index.html")
        print(f"  Spiżarnia: http://localhost:{PORT}/pantry.html")
        print("Ctrl+C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
