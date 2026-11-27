"""Painel de controle do Chaos & Auto-Recovery.

Rodar:  python controller/app.py   →  http://localhost:18080
"""
import os
import time
from datetime import datetime
from pathlib import Path

import uvicorn
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

import reports
from engine import Engine
from storage import Storage

HERE = Path(__file__).parent
CFG = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
GRAFANA_URL = os.environ.get("GRAFANA_URL", CFG.get("grafana_url", "http://localhost:13000"))

storage = Storage(HERE.parent / "data" / "auto-recovery.db")
engine = Engine(CFG, storage)

RANGES = {"15m": (900, "Últimos 15 minutos"), "1h": (3600, "Última hora"), "6h": (21600, "Últimas 6 horas"),
          "24h": (86400, "Últimas 24 horas"), "7d": (604800, "Últimos 7 dias"), "30d": (2592000, "Últimos 30 dias")}


def _range(r: str):
    if r not in RANGES:
        raise HTTPException(400, f"período inválido; use {', '.join(RANGES)}")
    secs, label = RANGES[r]
    now = time.time()
    return now - secs, now, label


def _targets():
    return [dict(name=r.t.name, type=r.t.type_name) for r in engine.runners.values()]
app = FastAPI(title="Chaos Control")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.on_event("startup")
def _start():
    engine.start()


@app.get("/")
def index():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/state")
def state():
    return engine.snapshot() | {"grafana_url": GRAFANA_URL}


@app.post("/api/chaos/{mode}")
def chaos(mode: str):
    if mode not in ("start", "pause"):
        raise HTTPException(400, "use start|pause")
    engine.set_running(mode == "start")
    return {"running": engine.running}


@app.post("/api/dry-run/{on}")
def dry_run(on: str):
    engine.dry_run = on == "on"
    engine.log("motor", f"dry-run {'LIGADO' if engine.dry_run else 'DESLIGADO'}")
    return {"dry_run": engine.dry_run}


@app.post("/api/targets/{name}/{action}")
def target_action(name: str, action: str):
    r = engine.runners.get(name)
    if not r:
        raise HTTPException(404, "alvo não encontrado")
    try:
        r.action(action)
    except Exception as e:  # noqa: BLE001
        engine.log(name, f"falha em '{action}': {e}", "error")
        raise HTTPException(400, str(e))
    return r.snapshot()


@app.get("/api/history")
def history(range: str = "1h"):
    since, until, label = _range(range)
    incs = storage.incidents(since, until)
    return dict(
        since=since, until=until, label=label, targets=_targets(),
        summary=storage.summary(_targets(), since, until),
        incidents=[dict(target=i["target"], t=i["started_at"], duration=i["duration"],
                        outcome=i["outcome"], origin=i["origin"]) for i in incs],
    )


@app.get("/api/report.{fmt}")
def report(fmt: str, range: str = "24h"):
    since, until, label = _range(range)
    ds = reports.build_dataset(storage, _targets(), since, until, label)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    if fmt == "pdf":
        body, mime = reports.render_pdf(ds), "application/pdf"
    elif fmt == "xlsx":
        body, mime = reports.render_xlsx(ds), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        raise HTTPException(400, "formato inválido; use pdf ou xlsx")
    engine.log("relatórios", f"relatório {fmt.upper()} gerado ({label})")
    return Response(body, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="relatorio-resiliencia-{range}-{stamp}.{fmt}"'})


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AR_CONTROLLER_PORT", 18080)))
