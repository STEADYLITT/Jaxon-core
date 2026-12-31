"""ADR-266: how fast Jarvis's 3D world draws here. Run by .github/workflows/jarvis-speed.yml,
or by hand: python services/api/tests/jarvis_speed.py. Pretend work, no Jackson, no network."""
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

API = Path(__file__).resolve().parents[1] / "jackson_api"
PAGE = """<!doctype html><link rel=stylesheet href=/jarvis/jarvis.css><style>canvas{position:fixed;
inset:0;width:100%;height:100%}</style><canvas id=c></canvas><script>window.JSTATE={}</script>
<script type=module>import {make} from "/jarvis/world.js";
const st=["building","waiting","finished","not_started"];
const work=Array.from({length:44},(_,i)=>({id:"w"+i,title:"Piece of work "+i,state:st[i%4],
steps:[i%7+1,8],work_group:"g"+i%4,company_group:"g"+(4+i%6)}));
const groups=Array.from({length:10},(_,i)=>({key:"g"+i,id:"i"+i,kind:i<4?"work":"company",
name:"Group "+i,finished:3,building:4,waiting:1,not_started:2,asks:0}));
window.w=make(document.getElementById("c"),{force:FORCE,onPick(){},onGroup(){},
onSettle(){window.settled=1},onFail(e){window.failed=e}});w.board({groups,work,asks:[]});w.wake();
</script>"""


class Files(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/auto", "/full"):
            body = PAGE.replace("FORCE", "true" if p == "/full" else "false").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def translate_path(self, path):
        name = Path(path.split("?")[0]).name
        return str(API / ("console/vendor" if "/vendor/" in path else "jarvis_page") / name)

    def log_message(self, *a):
        pass


COUNT = """ms => new Promise(ok => { let n = 0, worst = 0, last = 0; const a = performance.now();
 const f = t => { if (last) worst = Math.max(worst, t - last); last = t; n += 1;
  t - a < ms ? requestAnimationFrame(f) : ok({fps: Math.round(n / (t - a) * 1000),
   worst_ms: Math.round(worst)}) }; requestAnimationFrame(f) })"""


def main() -> int:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Files))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False)
        for name, w, h in (("1080p", 1920, 1080), ("4k", 3840, 2160)):
            for mode in ("full", "auto"):  # everything on, then letting it adjust itself
                pg = b.new_page(viewport={"width": w, "height": h})
                errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                pg.goto(f"http://127.0.0.1:{srv.server_port}/{mode}")
                pg.wait_for_function("window.w")
                out = {"size": name, "mode": mode, "gpu": pg.evaluate("w.gpu"),
                       "opening": pg.evaluate(COUNT, 6000)}
                pg.wait_for_function("window.settled || window.failed", timeout=60000)
                pg.wait_for_timeout(4000 if mode == "auto" else 500)
                out["settled"] = pg.evaluate(COUNT, 5000)
                out["self"] = pg.evaluate("w.stats")
                out["failed"] = pg.evaluate("window.failed || ''")
                out["errors"] = errs
                bad += bool(errs)
                print(json.dumps(out), flush=True)
                pg.screenshot(path=f"speed-{name}-{mode}.png")
                pg.close()
        b.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
