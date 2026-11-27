"""Histórico (SQLite) e relatórios PDF/Excel."""
import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "controller"))
import reports  # noqa: E402
from storage import Storage, percentile  # noqa: E402

T = [dict(name="app", type="docker"), dict(name="vm", type="vmware")]


def seeded(tmp_path):
    s = Storage(tmp_path / "t.db")
    now = time.time()
    s.created_at = now - 1000           # histórico existe há 1000 s
    for i, d in enumerate([2.0, 4.0, 6.0]):
        inc = s.open_incident("app", "docker", "caos", now - 900 + i * 100)
        s.close_incident(inc, "recovered", now - 900 + i * 100 + d, d)
    s.open_incident("vm", "vmware", "manual", now - 50)   # fica pendente
    inc = s.open_incident("vm", "vmware", "caos", now - 500)
    s.close_incident(inc, "failed")
    s.add_event(now, "app", "warn", "falha injetada")
    return s, now


def test_percentile():
    assert percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert percentile([], 0.9) is None


def test_summary_stats_and_availability(tmp_path):
    s, now = seeded(tmp_path)
    app, vm = s.summary(T, now - 3600, now)
    assert (app["injections"], app["recovered"], app["failed"]) == (3, 3, 0)
    assert app["mttr"] == 4.0 and app["min"] == 2.0 and app["max"] == 6.0
    assert app["downtime"] == 12.0
    # janela recortada no início do histórico: 12 s fora em 1000 s
    assert abs(app["availability"] - 98.8) < 0.01
    assert vm["failed"] == 1 and vm["mttr"] is None


def test_pending_marked_failed_on_restart(tmp_path):
    seeded(tmp_path)
    s2 = Storage(tmp_path / "t.db")
    assert all(i["outcome"] != "pending" for i in s2.incidents(0))


def test_pdf_and_xlsx(tmp_path):
    from openpyxl import load_workbook
    s, now = seeded(tmp_path)
    ds = reports.build_dataset(s, T, now - 3600, now, "Última hora")
    assert ds["kpi"]["injections"] == 5 and ds["kpi"]["success"] == 60.0
    pdf = reports.render_pdf(ds)
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000
    wb = load_workbook(io.BytesIO(reports.render_xlsx(ds)))
    assert wb.sheetnames == ["Resumo", "Incidentes", "Eventos"]
    assert len(wb["Resumo"]._charts) == 2 and len(wb["Incidentes"]._charts) == 1
    assert wb["Incidentes"].max_row == 6


def test_empty_period(tmp_path):
    s = Storage(tmp_path / "e.db")
    ds = reports.build_dataset(s, T, time.time() - 60, time.time(), "15 min")
    assert reports.render_pdf(ds).startswith(b"%PDF")
    reports.render_xlsx(ds)
