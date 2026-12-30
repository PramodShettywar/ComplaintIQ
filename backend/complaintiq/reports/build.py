"""Downloadable CSV and PDF reports."""
import io
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .. import store
from ..config import get_policy
from ..db import Cluster, session

KINDS = {"complaints": "Complaint analytics report", "root-cause": "Root cause report", "escalations": "Escalation report"}
BLUE = colors.HexColor("#1b64be")
SAFE = ["id", "category", "issue", "submitted_at", "channel", "status", "priority", "sentiment", "urgency", "resolution_hours", "due_at", "sla_state", "escalated", "is_repeat"]


def window(days: int | None) -> pd.DataFrame:
    df = store.ops_frame()
    return df if not days else df[df.submitted_at > pd.Timestamp(store.now()) - pd.Timedelta(days=days)]


def table_for(kind: str, days: int | None) -> pd.DataFrame:
    """The data behind each report. Customer IDs and complaint text are left out on purpose."""
    d = window(days)
    if kind == "complaints":
        return d[SAFE].sort_values("submitted_at", ascending=False)
    if kind == "escalations":
        return d[d.escalated | d.sla_state.isin(["overdue", "at_risk"])][SAFE].sort_values(["priority", "due_at"])
    with session() as s:
        cs = s.query(Cluster).order_by(Cluster.size.desc()).all()
    return pd.DataFrame([{"cluster_id": c.id, "category": c.category, "pattern": c.label, "complaints": c.size, "last_28_days": c.detail["last_28_days"], "usual_per_28_days": c.detail["previous_84_days_per_28"],
                          "top_terms": ", ".join(c.detail["top_terms"]), "hypotheses_unconfirmed": "; ".join(c.detail["hypotheses"]), "rca_status": c.rca_status, "confirmed_cause": c.confirmed_cause or ""} for c in cs])


def _csv_safe(v):
    """Stop spreadsheet formula injection."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v


def to_csv(kind: str, days: int | None) -> bytes:
    return table_for(kind, days).map(_csv_safe).to_csv(index=False).encode()


_ss = getSampleStyleSheet()
_H = ParagraphStyle("h", parent=_ss["Heading2"], textColor=BLUE, spaceBefore=10, fontSize=12.5)
_B = ParagraphStyle("b", parent=_ss["BodyText"], fontSize=9, leading=12.5)
_S = ParagraphStyle("s", parent=_B, fontSize=8, leading=10)
_W = ParagraphStyle("w", parent=_S, textColor=colors.white, fontName="Helvetica-Bold")


def _p(t, st=_B):
    return Paragraph(escape(str(t)).replace("₹", "Rs "), st)


def _tbl(rows: list[list], widths: list[float]) -> Table:
    t = Table([[_p(c, _W) for c in rows[0]]] + [[_p(c, _S) for c in r] for r in rows[1:]], colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLUE), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6fb")]), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 0), (-1, -1), .25, colors.HexColor("#d5dbe5")), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _bars(s: pd.Series) -> Drawing:
    s = s.head(12)[::-1]
    dr = Drawing(480, 18 * len(s) + 24)
    b = HorizontalBarChart()
    b.x, b.y, b.width, b.height = 170, 14, 280, 18 * len(s)
    b.data, b.categoryAxis.categoryNames = [list(map(float, s))], [str(i)[:38] for i in s.index]
    b.bars[0].fillColor, b.bars[0].strokeColor, b.barWidth, b.groupSpacing = BLUE, None, 9, 6
    b.categoryAxis.labels.fontSize = b.valueAxis.labels.fontSize = 7.5
    b.valueAxis.valueMin, b.barLabelFormat, b.barLabels.nudge, b.barLabels.fontSize = 0, "%d", 12, 7
    dr.add(b)
    return dr


def _doc(title: str, story: list) -> bytes:
    buf = io.BytesIO()

    def foot(c, d):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.grey)
        c.drawString(18 * mm, 10 * mm, "ComplaintIQ. Synthetic demonstration data. Internal use only.")
        c.drawRightString(192 * mm, 10 * mm, f"Page {d.page}")
        c.restoreState()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title=title, author="ComplaintIQ").build(story, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()


def to_pdf(kind: str, days: int | None) -> bytes:
    d, now, title = window(days), store.now(), KINDS[kind]
    pend, done = d[d.pending], d[~d.pending]
    st = [Paragraph(title, _ss["Title"]), _p(f"Period: {'last ' + str(days) + ' days' if days else 'all data'}. Data as of {now:%d %b %Y %H:%M}. SLA figures use {get_policy()['policy_source']}.")]
    if d.empty:
        return _doc(title, st + [_p("No complaints fall in this period.")])
    if kind == "complaints":
        st += [Paragraph("Key figures", _H), _tbl([["Total", "Pending", "Resolved", "Critical", "Average resolution", "SLA breach rate"],
                [f"{len(d):,}", f"{len(pend):,}", f"{len(done):,}", f"{(d.priority == 'Critical').sum():,}", f"{done.resolution_hours.mean() / 24:.1f} days", f"{(done.sla_state == 'breached').mean():.1%}"]], [29] * 6),
               KeepTogether([Paragraph("Complaints by category", _H), _bars(d.category.value_counts())]), Paragraph("Most frequent issues", _H),
               _tbl([["Issue", "Category", "Complaints", "Negative", "Escalated"]] + [[i, g.category.iloc[0], f"{len(g):,}", f"{(g.sentiment == 'negative').mean():.0%}", f"{g.escalated.mean():.1%}"]
                     for i, g in sorted(d.groupby("issue"), key=lambda x: -len(x[1]))[:12]], [66, 46, 22, 20, 20])]
    elif kind == "root-cause":
        t = table_for(kind, days)
        em = (store.get_result("emerging") or {}).get("items", [])
        st += [_p("Clusters are detected text patterns over the full dataset. Causes listed are hypotheses unless the status is 'confirmed'."), Paragraph("Emerging issues", _H),
               _tbl([["Issue", "Last 28 days", "Expected", "Growth"]] + [[e["issue"], e["recent_count"], e["expected_count"], f"{e['growth']:.0%}"] for e in em], [90, 28, 28, 28]) if em else _p("None detected."),
               Paragraph("Largest complaint patterns", _H), _tbl([["Pattern", "Complaints", "Last 28 days", "Possible causes (unconfirmed)", "Status"]] + [[r.pattern, f"{r.complaints:,}", r.last_28_days, r.confirmed_cause or r.hypotheses_unconfirmed, r.rca_status.replace("_", " ")] for r in t.head(20).itertuples()], [50, 21, 21, 58, 24])]
    else:
        od = pend[pend.sla_state == "overdue"].sort_values("due_at")
        st += [Paragraph("Key figures", _H), _tbl([["Escalated", "Escalation rate", "Overdue", "At risk", "Pending"], [f"{d.escalated.sum():,}", f"{d.escalated.mean():.1%}", f"{len(od):,}", f"{(pend.sla_state == 'at_risk').sum():,}", f"{len(pend):,}"]], [34.8] * 5),
               KeepTogether([Paragraph("Escalated complaints by category", _H), _bars(d[d.escalated].category.value_counts()) if d.escalated.any() else _p("None.")]), Paragraph("Longest overdue cases", _H),
               _tbl([["Complaint", "Issue", "Priority", "Due", "Days overdue"]] + [[r.id, r.issue, r.priority, f"{r.due_at:%d %b %Y}", f"{(now - r.due_at).total_seconds() / 86400:.1f}"] for r in od.head(25).itertuples()], [28, 76, 20, 26, 24]) if len(od) else _p("No overdue cases.")]
    return _doc(title, st)


def investigation_pdf(report: dict) -> bytes:
    """PDF for one agent-generated investigation report."""
    st = [Paragraph(escape(report["title"]), _ss["Title"]), _p(report["generated_for"])]
    for s in report["sections"]:
        st.append(Paragraph(escape(s["heading"]), _H))
        if s.get("text"):
            st.append(_p(s["text"]))
        st += [_p("• " + str(i)) for i in s.get("items", [])]
    return _doc(report["title"], st + [Spacer(1, 6)])
