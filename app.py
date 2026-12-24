import asyncio, html, json, os, sqlite3, time, uuid, base64
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl
import agent

os.makedirs(agent.SHOTS, exist_ok=True)
db = sqlite3.connect("data/agent.db", check_same_thread=False, isolation_level=None)
for t in ("runs", "tests", "bugs"):
    db.execute(f"create table if not exists {t}(id text primary key, run text, data text)")
def put(t, id, run, d): db.execute(f"insert or replace into {t} values(?,?,?)", (id, run, json.dumps(d)))
def rows(t): return [json.loads(r[0]) for r in db.execute(f"select data from {t} order by rowid")]
def get(t, id):
    r = db.execute(f"select data from {t} where id=?", (id,)).fetchone()
    if not r: raise HTTPException(404, "Not found")
    return json.loads(r[0])
OPTS, TASKS = {}, set()   # credentials stay in memory only

class Save:
    def run(self, r): put("runs", r["id"], r["id"], r)
    def test(self, run, sc, res):
        tid = uuid.uuid4().hex
        put("tests", tid, run, dict(id=tid, run=run, scenario=sc, **res, at=time.strftime("%F %T")))
        if res["status"] != "failed": return
        bid = f"BUG-{len(rows('bugs'))+1:04d}"
        steps = [f"Open {sc['url']}"] + ([f"Submit the form with {sc['data']['mode']} input"] if sc["kind"] == "form" else [sc["title"]])
        fix = {"load": "Fix the server response or script error.", "visual": "Fix the CSS or asset path at this width.",
               "link": "Update the URL or restore the page.", "click": "Attach a working handler with visible feedback.",
               "form": "Validate on client and server and show a clear message.", "journey": "Trace the failing step."}[sc["kind"]]
        put("bugs", bid, run, dict(id=bid, run=run, title="Failed: " + sc["title"], description=res["actual"],
            category=sc["category"], severity=sc["severity"], steps=steps, expected=sc["title"], actual=res["actual"],
            shot=res["shot"], logs=res["logs"], url=sc["url"], solution=fix, scenario=sc, state="Open", history=[]))

app = FastAPI()
app.mount("/shots", StaticFiles(directory=agent.SHOTS), name="shots")

class New(BaseModel):
    url: HttpUrl
    authorized: bool
    submit: bool = False
    user: str = ""
    password: str = ""

async def job(r, opts):
    try: await agent.run(r, opts, Save())
    except Exception as e: r.update(status="failed", action=str(e)[:300])
    Save().run(r)

@app.post("/api/runs")
async def start(n: New):
    if not n.authorized: raise HTTPException(400, "Confirm you are authorized to test this site")
    if any(r["status"] == "running" for r in rows("runs") if r["id"] in OPTS): raise HTTPException(409, "A test is already running")
    r = dict(id=uuid.uuid4().hex[:8], url=str(n.url), status="running", page="", action="Starting", elements=0, at=time.strftime("%F %T"))
    OPTS[r["id"]] = n.model_dump(exclude={"url"}); Save().run(r)
    task = asyncio.create_task(job(r, OPTS[r["id"]])); TASKS.add(task); task.add_done_callback(TASKS.discard)
    return r

@app.get("/api/state")
def state(): return dict(runs=rows("runs"), tests=rows("tests"), bugs=rows("bugs"))

@app.post("/api/bugs/{bid}/retest")
async def retest(bid: str):
    from playwright.async_api import async_playwright
    b = get("bugs", bid)
    async with async_playwright() as p:
        br = await p.chromium.launch()
        res = await agent.execute(br, b["scenario"], OPTS.get(b["run"], {"submit": False}))
        await br.close()
    b["state"] = {"passed": "Fixed", "failed": "Still Existing"}.get(res["status"], "Unable to Verify")
    b["history"].append(dict(at=time.strftime("%F %T"), state=b["state"], note=res["actual"], shot=res["shot"]))
    put("bugs", bid, b["run"], b)
    return b

def report_html(run):
    r, e = get("runs", run), lambda x: html.escape(str(x))
    out = f"<meta charset=utf-8><style>body{{font:14px sans-serif;margin:30px}}img{{max-width:100%;max-height:600px}}</style><h1>Test report</h1><p>{e(r['url'])} ({e(r['at'])})</p>"
    tests = [t for t in rows("tests") if t["run"] == run]
    out += "<p>" + ", ".join(f"{s}: {sum(t['status']==s for t in tests)}" for s in ("passed","failed","skipped","unverified")) + "</p>"
    for b in [b for b in rows("bugs") if b["run"] == run]:
        out += f"<hr><h2>{b['id']} {e(b['title'])}</h2>" + "".join(f"<p><b>{k.title()}:</b> {e(b[k])}</p>" for k in ("severity","category","state","url","description","steps","expected","actual","logs","solution"))
        if b["shot"]:
            with open(f"{agent.SHOTS}/{b['shot']}", "rb") as f: out += f"<img src='data:image/png;base64,{base64.b64encode(f.read()).decode()}'>"
    return out

@app.get("/api/runs/{run}/report.{fmt}")
async def report(run: str, fmt: str):
    get("runs", run)
    if fmt == "json": return {"run": get("runs", run), "tests": [t for t in rows("tests") if t["run"] == run], "bugs": [b for b in rows("bugs") if b["run"] == run]}
    if fmt == "html": return HTMLResponse(report_html(run))
    if fmt != "pdf": raise HTTPException(404)
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        br = await p.chromium.launch(); page = await br.new_page()
        await page.set_content(report_html(run)); pdf = await page.pdf(format="A4"); await br.close()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=report-{run}.pdf"})

@app.get("/demo")
def demo(): return FileResponse("static/demo.html")
@app.get("/")
def home(): return FileResponse("static/index.html")
