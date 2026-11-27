"""Relatórios de resiliência em PDF (reportlab) e Excel (openpyxl)."""
import io
from datetime import datetime

# Paleta categórica (validada para daltonismo, ordem fixa) e tokens de texto
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
INK, INK_2, MUTED, LINE, BRAND = "#0b0f17", "#3d4656", "#6b7585", "#d9dee6", "#0f1b2d"
OK, ERR = "#1f8f55", "#c63b3b"


def _dt(ts, fmt="%d/%m/%Y %H:%M:%S"):
    return datetime.fromtimestamp(ts).strftime(fmt) if ts else ""


def _num(v, suf=""):
    return "–" if v is None else f"{v:.2f}{suf}".replace(".", ",")


def build_dataset(storage, targets, since, until, label):
    summary = storage.summary(targets, since, until)
    incidents = storage.incidents(since, until)
    events = storage.events(since, until)
    tot_inj = sum(s["injections"] for s in summary)
    tot_rec = sum(s["recovered"] for s in summary)
    tot_fail = sum(s["failed"] for s in summary)
    durs = [i["duration"] for i in incidents if i["outcome"] == "recovered"]
    return dict(
        label=label, since=since, until=until, generated=datetime.now(),
        summary=summary, incidents=incidents, events=events,
        kpi=dict(
            targets=len(targets), injections=tot_inj, recovered=tot_rec, failed=tot_fail,
            mttr=round(sum(durs) / len(durs), 2) if durs else None,
            success=round(100 * tot_rec / tot_inj, 1) if tot_inj else None,
            availability=round(sum(s["availability"] for s in summary) / len(summary), 3) if summary else None,
        ),
    )


# =====================================================================
# PDF
# =====================================================================
def render_pdf(ds) -> bytes:
    from reportlab.graphics.charts.barcharts import HorizontalBarChart
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.graphics.widgets.markers import makeMarker
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    C = colors.HexColor
    W, H = A4
    M = 16 * mm
    CW = W - 2 * M
    buf = io.BytesIO()

    st = dict(
        h2=ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, textColor=C(INK),
                          spaceBefore=12, spaceAfter=6),
        body=ParagraphStyle("b", fontName="Helvetica", fontSize=8.8, textColor=C(INK_2), leading=12),
        kpi=ParagraphStyle("k", fontName="Helvetica-Bold", fontSize=17, leading=22, spaceBefore=2),
        note=ParagraphStyle("n", fontName="Helvetica", fontSize=7.8, textColor=C(MUTED), leading=10),
        cell=ParagraphStyle("c", fontName="Helvetica", fontSize=7.8, textColor=C(INK), leading=9.5,
                            alignment=TA_LEFT),
    )

    def chrome(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(C(BRAND))
        canvas.rect(0, H - 30 * mm, W, 30 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawString(M, H - 15 * mm, "Relatório de Resiliência")
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(C("#b8c4d6"))
        canvas.drawString(M, H - 21 * mm, f"Chaos & Auto-Recovery  ·  Período: {ds['label']}  "
                                          f"({_dt(ds['since'], '%d/%m/%Y %H:%M')} – {_dt(ds['until'], '%d/%m/%Y %H:%M')})")
        canvas.setFillColor(C(MUTED))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(M, 10 * mm, f"Gerado em {ds['generated']:%d/%m/%Y %H:%M}")
        canvas.drawRightString(W - M, 10 * mm, f"Página {doc.page}")
        canvas.setStrokeColor(C(LINE))
        canvas.line(M, 14 * mm, W - M, 14 * mm)
        canvas.restoreState()

    k = ds["kpi"]
    story = []

    # ---- KPIs -------------------------------------------------------------
    def kpi_cell(label, value, sub=""):
        return [Paragraph(f'<font size="7.5" color="{MUTED}">{label.upper()}</font>', st["body"]),
                Paragraph(f'<font name="Helvetica-Bold" size="17" color="{INK}">{value}</font>', st["kpi"]),
                Paragraph(f'<font size="7.5" color="{MUTED}">{sub}</font>', st["body"])]

    kpis = [
        kpi_cell("Disponibilidade média", _num(k["availability"], "%") if k["availability"] is not None else "–", "Média entre os alvos"),
        kpi_cell("MTTR", _num(k["mttr"], " s"), "Tempo médio de recuperação"),
        kpi_cell("Falhas injetadas", str(k["injections"]), f"{k['recovered']} recuperadas"),
        kpi_cell("Sem recuperação", str(k["failed"]),
                 f"Taxa de sucesso {_num(k['success'], '%')}" if k["success"] is not None else "Sem falhas no período"),
    ]
    t = Table([kpis], colWidths=[CW / 4] * 4, rowHeights=[22 * mm])
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, C(LINE)), ("INNERGRID", (0, 0), (-1, -1), 0.6, C(LINE)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BACKGROUND", (0, 0), (-1, -1), C("#f7f9fc")),
    ]))
    story += [Spacer(1, 16 * mm), t]

    targets = [s["target"] for s in ds["summary"]]
    color_of = {name: C(SERIES[i % len(SERIES)]) for i, name in enumerate(targets)}

    # ---- gráfico: MTTR por alvo ------------------------------------------
    summ = [s for s in ds["summary"] if s["mttr"] is not None]
    if summ:
        h = 18 + 16 * len(summ) + 22
        d = Drawing(CW, h)
        bc = HorizontalBarChart()
        bc.x, bc.y, bc.width, bc.height = 95, 20, CW - 140, h - 30
        bc.data = [[s["mttr"] for s in summ]]
        bc.categoryAxis.categoryNames = [s["target"] for s in summ]
        bc.categoryAxis.labels.fontName = "Helvetica"
        bc.categoryAxis.labels.fontSize = 7.5
        bc.categoryAxis.labels.fillColor = C(INK_2)
        bc.categoryAxis.strokeColor = C(LINE)
        bc.categoryAxis.reverseDirection = 1
        bc.valueAxis.valueMin = 0
        bc.valueAxis.labels.fontSize = 7
        bc.valueAxis.labels.fillColor = C(MUTED)
        bc.valueAxis.strokeColor = C(LINE)
        bc.valueAxis.visibleGrid = 1
        bc.valueAxis.gridStrokeColor = C("#edf0f4")
        bc.valueAxis.labelTextFormat = "%0.1fs"
        bc.barWidth = 9
        bc.groupSpacing = 6
        bc.bars[0].strokeColor = None
        for i, s in enumerate(summ):
            bc.bars[(0, i)].fillColor = color_of[s["target"]]
        bc.barLabelFormat = lambda v: _num(v, " s")
        bc.barLabels.fontSize = 7
        bc.barLabels.fillColor = C(INK_2)
        bc.barLabels.boxAnchor = "w"
        bc.barLabels.dx = 4
        d.add(bc)
        story += [Paragraph("MTTR por alvo", st["h2"]), d]

    # ---- gráfico: tempo de recuperação ao longo do tempo -----------------
    rec = [i for i in ds["incidents"] if i["outcome"] == "recovered"]
    if rec:
        h = 150
        d = Drawing(CW, h)
        lp = LinePlot()
        lp.x, lp.y, lp.width, lp.height = 40, 38, CW - 50, h - 50
        series = [n for n in targets if any(i["target"] == n for i in rec)]
        lp.data = [[(i["started_at"], i["duration"]) for i in rec if i["target"] == n] for n in series]
        for idx, n in enumerate(series):
            ln = lp.lines[idx]
            ln.strokeColor = color_of[n]
            ln.strokeWidth = 1.4
            ln.symbol = makeMarker("Circle", size=3.6, fillColor=color_of[n], strokeColor=colors.white,
                                   strokeWidth=0.6)
        # eixo X ajustado aos dados (com folga), não ao período inteiro
        t_lo, t_hi = rec[0]["started_at"], rec[-1]["started_at"]
        pad = max((t_hi - t_lo) * 0.06, 15)
        lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = t_lo - pad, t_hi + pad
        span = lp.xValueAxis.valueMax - lp.xValueAxis.valueMin
        fmt = "%H:%M:%S" if span <= 900 else ("%H:%M" if span <= 86400 else "%d/%m %H:%M")
        lp.xValueAxis.labelTextFormat = lambda v: datetime.fromtimestamp(v).strftime(fmt)
        lp.xValueAxis.labels.fontSize = 7
        lp.xValueAxis.labels.fillColor = C(MUTED)
        lp.xValueAxis.strokeColor = C(LINE)
        lp.yValueAxis.valueMin = 0
        lp.yValueAxis.labels.fontSize = 7
        lp.yValueAxis.labels.fillColor = C(MUTED)
        lp.yValueAxis.labelTextFormat = "%0.0fs"
        lp.yValueAxis.strokeColor = C(LINE)
        lp.yValueAxis.visibleGrid = 1
        lp.yValueAxis.gridStrokeColor = C("#edf0f4")
        d.add(lp)
        # legenda
        x = 40
        for n in series:
            d.add(Rect(x, 6, 8, 8, fillColor=color_of[n], strokeColor=None))
            d.add(String(x + 12, 7, n, fontName="Helvetica", fontSize=7.5, fillColor=C(INK_2)))
            x += 20 + 4.2 * len(n)
        story += [Paragraph("Tempo de recuperação por incidente", st["h2"]), d]

    # ---- tabela por alvo --------------------------------------------------
    head = ["Alvo", "Tipo", "Falhas", "Recup.", "Sem rec.", "MTTR", "p95", "Mín", "Máx", "Indisp.", "Disponib."]
    rows = [head] + [[
        s["target"], s["type"], s["injections"], s["recovered"], s["failed"],
        _num(s["mttr"], "s"), _num(s["p95"], "s"), _num(s["min"], "s"), _num(s["max"], "s"),
        f"{s['downtime']:.0f}s", _num(s["availability"], "%"),
    ] for s in ds["summary"]]
    t = Table(rows, colWidths=[30*mm, 16*mm] + [(CW - 46*mm) / 9] * 9, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5), ("FONT", (0, 1), (-1, -1), "Helvetica", 7.8),
        ("TEXTCOLOR", (0, 0), (-1, 0), C(MUTED)), ("TEXTCOLOR", (0, 1), (-1, -1), C(INK)),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, C(INK_2)), ("LINEBELOW", (0, 1), (-1, -1), 0.4, C(LINE)),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for r, s in enumerate(ds["summary"], start=1):
        if s["failed"]:
            style.append(("TEXTCOLOR", (4, r), (4, r), C(ERR)))
    t.setStyle(TableStyle(style))
    story += [KeepTogether([Paragraph("Resumo por alvo", st["h2"]), t]),
              Paragraph("Disponibilidade = 1 − (tempo indisponível causado pelos incidentes ÷ duração do período). "
                        "p95 = 95% dos incidentes recuperaram em até esse tempo.", st["note"])]

    # ---- incidentes -------------------------------------------------------
    incs = ds["incidents"][-300:]
    if incs:
        rows = [["Início", "Alvo", "Tipo", "Origem", "Resultado", "Duração"]] + [[
            _dt(i["started_at"]), i["target"], i["type"], i["origin"],
            {"recovered": "Recuperado", "failed": "Sem recuperação", "pending": "Em andamento"}[i["outcome"]],
            _num(i["duration"], "s"),
        ] for i in reversed(incs)]
        t = Table(rows, colWidths=[34*mm, 34*mm, 20*mm, 20*mm, 30*mm, CW - 138*mm], repeatRows=1)
        style = [
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5), ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
            ("TEXTCOLOR", (0, 0), (-1, 0), C(MUTED)), ("LINEBELOW", (0, 0), (-1, 0), 0.8, C(INK_2)),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, C(LINE)), ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]
        for r, row in enumerate(rows[1:], start=1):
            style.append(("TEXTCOLOR", (4, r), (4, r), C(ERR) if row[4] == "Sem recuperação" else C(OK)))
        t.setStyle(TableStyle(style))
        title = "Incidentes" + (f" (últimos {len(incs)})" if len(ds["incidents"]) > len(incs) else "")
        story += [Paragraph(title, st["h2"]), t]
    else:
        story += [Paragraph("Incidentes", st["h2"]),
                  Paragraph("Nenhuma falha foi injetada no período selecionado.", st["body"])]

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=22 * mm,
                            bottomMargin=18 * mm, title="Relatório de Resiliência", author="Chaos & Auto-Recovery")
    doc.build(story, onFirstPage=chrome, onLaterPages=chrome)
    return buf.getvalue()


# =====================================================================
# Excel
# =====================================================================
def render_xlsx(ds) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference, ScatterChart, Series
    from openpyxl.chart.marker import Marker
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    hdr_fill = PatternFill("solid", fgColor=BRAND[1:])
    hdr_font = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
    thin = Border(bottom=Side(style="thin", color=LINE[1:]))
    muted = Font(name="Calibri", color=MUTED[1:], size=9)

    def table(ws, top, headers, rows, widths=None, formats=None):
        for c, h in enumerate(headers, 1):
            cell = ws.cell(top, c, h)
            cell.fill, cell.font = hdr_fill, hdr_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for r, row in enumerate(rows, top + 1):
            for c, v in enumerate(row, 1):
                cell = ws.cell(r, c, v)
                cell.border = thin
                if formats and formats.get(c):
                    cell.number_format = formats[c]
        if widths:
            for c, w in enumerate(widths, 1):
                ws.column_dimensions[get_column_letter(c)].width = w
        return top + len(rows)

    # ---- Resumo -----------------------------------------------------------
    ws = wb.active
    ws.title = "Resumo"
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Relatório de Resiliência — Chaos & Auto-Recovery"
    ws["A1"].font = Font(name="Calibri", bold=True, size=16, color=INK[1:])
    ws["A2"] = (f"Período: {ds['label']} ({_dt(ds['since'], '%d/%m/%Y %H:%M')} – "
                f"{_dt(ds['until'], '%d/%m/%Y %H:%M')})  ·  Gerado em {ds['generated']:%d/%m/%Y %H:%M}")
    ws["A2"].font = muted

    k = ds["kpi"]
    kp = [("Disponibilidade média", (k["availability"] or 0) / 100 if k["availability"] is not None else None, "0.000%"),
          ("MTTR (s)", k["mttr"], "0.00"), ("Falhas injetadas", k["injections"], "0"),
          ("Recuperadas", k["recovered"], "0"), ("Sem recuperação", k["failed"], "0"),
          ("Taxa de sucesso", (k["success"] or 0) / 100 if k["success"] is not None else None, "0.0%")]
    for i, (label, val, fmt) in enumerate(kp):
        col = 1 + i * 2
        ws.merge_cells(start_row=4, start_column=col, end_row=4, end_column=col + 1)
        ws.merge_cells(start_row=5, start_column=col, end_row=5, end_column=col + 1)
        a = ws.cell(4, col, label.upper())
        a.font = Font(name="Calibri", size=8, bold=True, color=MUTED[1:])
        b = ws.cell(5, col, val if val is not None else "–")
        b.font = Font(name="Calibri", size=18, bold=True, color=INK[1:])
        b.number_format = fmt
        for c in (col, col + 1):
            for r in (4, 5):
                ws.cell(r, c).fill = PatternFill("solid", fgColor="F3F6FA")
    ws.row_dimensions[5].height = 30

    heads = ["Alvo", "Tipo", "Falhas", "Recuperadas", "Sem recuperação", "MTTR (s)", "p95 (s)",
             "Mín (s)", "Máx (s)", "Indisponível (s)", "Disponibilidade"]
    rows = [[s["target"], s["type"], s["injections"], s["recovered"], s["failed"], s["mttr"], s["p95"],
             s["min"], s["max"], s["downtime"], s["availability"] / 100] for s in ds["summary"]]
    top = 7
    end = table(ws, top, heads, rows, widths=[20, 10, 12, 13, 16, 11, 10, 10, 10, 15, 15],
                formats={6: "0.00", 7: "0.00", 8: "0.00", 9: "0.00", 10: "0.0", 11: "0.000%"})
    ws.freeze_panes = "A8"

    if rows:
        ch = BarChart()
        ch.type = "bar"
        ch.style = 2
        ch.title = "MTTR por alvo (s)"
        ch.y_axis.title = None
        ch.legend = None
        ch.add_data(Reference(ws, min_col=6, min_row=top, max_row=end), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=top + 1, max_row=end))
        ch.series[0].graphicalProperties.solidFill = SERIES[0][1:]
        ch.series[0].graphicalProperties.line.noFill = True
        ch.height, ch.width = 7, 15
        ws.add_chart(ch, f"A{end + 3}")

        ch2 = BarChart()
        ch2.type = "bar"
        ch2.style = 2
        ch2.title = "Disponibilidade por alvo"
        ch2.legend = None
        ch2.add_data(Reference(ws, min_col=11, min_row=top, max_row=end), titles_from_data=True)
        ch2.set_categories(Reference(ws, min_col=1, min_row=top + 1, max_row=end))
        ch2.series[0].graphicalProperties.solidFill = SERIES[2][1:]
        ch2.series[0].graphicalProperties.line.noFill = True
        ch2.y_axis.number_format = "0.0%"
        ch2.height, ch2.width = 7, 15
        ws.add_chart(ch2, f"G{end + 3}")

    # ---- Incidentes ---------------------------------------------------------
    wi = wb.create_sheet("Incidentes")
    out = {"recovered": "Recuperado", "failed": "Sem recuperação", "pending": "Em andamento"}
    irows = [[datetime.fromtimestamp(i["started_at"]), i["target"], i["type"], i["origin"], out[i["outcome"]],
              datetime.fromtimestamp(i["recovered_at"]) if i["recovered_at"] else None, i["duration"]]
             for i in ds["incidents"]]
    end = table(wi, 1, ["Início", "Alvo", "Tipo", "Origem", "Resultado", "Recuperado em", "Duração (s)"], irows,
                widths=[20, 20, 11, 10, 17, 20, 13],
                formats={1: "dd/mm/yyyy hh:mm:ss", 6: "dd/mm/yyyy hh:mm:ss", 7: "0.00"})
    wi.freeze_panes = "A2"
    if irows:
        wi.auto_filter.ref = f"A1:G{end}"
        # gráfico de dispersão: duração de cada incidente ao longo do tempo, uma série por alvo
        targets = [s["target"] for s in ds["summary"]]
        sc = ScatterChart()
        sc.title = "Tempo de recuperação por incidente (s)"
        sc.style = 2
        sc.x_axis.number_format = "hh:mm"
        sc.x_axis.title = None
        sc.height, sc.width = 8, 20
        # dados auxiliares por alvo (colunas à direita)
        col = 10
        for n_i, name in enumerate(targets):
            pts = [(r[0], r[6]) for r in irows if r[1] == name and r[6] is not None]
            if not pts:
                continue
            wi.cell(1, col, f"{name} (início)").font = muted
            wi.cell(1, col + 1, name).font = muted
            for j, (x, y) in enumerate(pts, 2):
                wi.cell(j, col, x).number_format = "dd/mm hh:mm:ss"
                wi.cell(j, col + 1, y)
            xs = Reference(wi, min_col=col, min_row=2, max_row=len(pts) + 1)
            ys = Reference(wi, min_col=col + 1, min_row=1, max_row=len(pts) + 1)
            s = Series(ys, xs, title_from_data=True)
            color = SERIES[n_i % len(SERIES)][1:]
            s.marker = Marker(symbol="circle", size=6)
            s.marker.graphicalProperties.solidFill = color
            s.marker.graphicalProperties.line.solidFill = color
            s.graphicalProperties.line.solidFill = color
            s.graphicalProperties.line.width = 19050
            sc.series.append(s)
            wi.column_dimensions[get_column_letter(col)].width = 16
            col += 2
        if sc.series:
            wi.add_chart(sc, "I" + str(max(end, 2) + 3) if end > 30 else "I14")

    # ---- Eventos ---------------------------------------------------------
    we = wb.create_sheet("Eventos")
    lv = {"info": "Info", "ok": "Sucesso", "warn": "Aviso", "error": "Erro"}
    erows = [[datetime.fromtimestamp(e["ts"]), e["target"], lv.get(e["level"], e["level"]), e["msg"]]
             for e in ds["events"]]
    end = table(we, 1, ["Data/hora", "Origem", "Nível", "Mensagem"], erows, widths=[20, 20, 10, 80],
                formats={1: "dd/mm/yyyy hh:mm:ss"})
    we.freeze_panes = "A2"
    if erows:
        we.auto_filter.ref = f"A1:D{end}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
