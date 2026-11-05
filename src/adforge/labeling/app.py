"""Local rating app: pairwise A/B/tie judgments with flags.

The screen shows left and right; the server maps the choice back to the pair's
canonical a/b order, so a label never depends on where an ad happened to appear.

    make label-app    # http://localhost:8000
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from adforge import config
from adforge.labeling.db import connect, next_item, pass_for, progress
from adforge.labeling.export import labels_csv, stats
from adforge.settings import REPO_ROOT, get_settings

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
app = FastAPI(title="AdForge rating")


def db():
    return connect(get_settings().data_dir / "labels.sqlite")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def canonical(side: str, left_is_a: bool) -> str:
    if side == "tie":
        return "tie"
    return "a" if (side == "left") == left_is_a else "b"


def card_context(con, go: bool = False) -> dict:
    p = progress(con)
    pass1_complete = p["pass1_done"] == p["pass1_total"]
    if pass1_complete and p["pass2_done"] == 0 and p["pass2_total"] and not go:
        return {"state": "break", "progress": p}
    item = next_item(con)
    if item is None:
        return {"state": "done", "progress": p}
    ads = {"a": json.loads(item["ad_a"]), "b": json.loads(item["ad_b"])}
    left, right = (ads["a"], ads["b"]) if item["left_is_a"] else (ads["b"], ads["a"])
    part = 2 if pass1_complete else 1
    done, total = (p["pass2_done"], p["pass2_total"]) if part == 2 else (p["pass1_done"], p["pass1_total"])
    return {
        "state": "item",
        "item": item,
        "left": left,
        "right": right,
        "part": part,
        "position": done + 1,
        "total": total,
        "started_at": now(),
        "progress": p,
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", card_context(db()))


@app.get("/card", response_class=HTMLResponse)
def card(request: Request, go: bool = False):
    return templates.TemplateResponse(request, "card.html", card_context(db(), go=go))


@app.post("/label/{item_id}", response_class=HTMLResponse)
def label(
    request: Request,
    item_id: str,
    side: str = Form(...),
    started_at: str = Form(...),
    left_unsupported: bool = Form(False),
    left_policy: bool = Form(False),
    right_unsupported: bool = Form(False),
    right_policy: bool = Form(False),
):
    if side not in ("left", "right", "tie"):
        raise HTTPException(400, "side must be left, right, or tie")
    con = db()
    item = con.execute("select * from items where item_id = ?", [item_id]).fetchone()
    if item is None:
        raise HTTPException(404, "unknown item")
    pass_name = pass_for(item["kind"])
    seen = con.execute("select 1 from labels where item_id = ? and pass = ?", [item_id, pass_name]).fetchone()
    if not seen:  # a double submit keeps the first label
        left_is_a = bool(item["left_is_a"])
        outcome = canonical(side, left_is_a)
        flags_a = (left_unsupported, left_policy) if left_is_a else (right_unsupported, right_policy)
        flags_b = (right_unsupported, right_policy) if left_is_a else (left_unsupported, left_policy)
        submitted_at = now()
        duration_ms = int(
            (datetime.fromisoformat(submitted_at) - datetime.fromisoformat(started_at)).total_seconds() * 1000
        )
        gold_correct = int(outcome == item["gold_outcome"]) if item["kind"] == "gold" else None
        con.execute(
            """
            insert into labels (item_id, pass, side, outcome,
                flag_unsupported_a, flag_unsupported_b, flag_policy_a, flag_policy_b,
                guideline_version, started_at, submitted_at, duration_ms, gold_correct)
            values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                item_id,
                pass_name,
                side,
                outcome,
                int(flags_a[0]),
                int(flags_b[0]),
                int(flags_a[1]),
                int(flags_b[1]),
                config.load("labeling")["guideline_version"],
                started_at,
                submitted_at,
                duration_ms,
                gold_correct,
            ],
        )
        con.commit()
    return templates.TemplateResponse(request, "card.html", card_context(con, go=pass_name == "pass2"))


@app.get("/stats", response_class=HTMLResponse)
def stats_page(request: Request):
    return templates.TemplateResponse(request, "stats.html", {"stats": stats(db())})


@app.get("/export.csv", response_class=PlainTextResponse)
def export_csv():
    return PlainTextResponse(labels_csv(db()), media_type="text/csv")


@app.get("/guidelines", response_class=PlainTextResponse)
def guidelines():
    path = REPO_ROOT / "docs" / f"guidelines_{config.load('labeling')['guideline_version']}.md"
    return PlainTextResponse(path.read_text() if path.exists() else "Guidelines not written yet.")
