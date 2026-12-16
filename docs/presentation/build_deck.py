"""Build the BimaAudit decks (python-pptx; PDF export needs PowerPoint on Windows).

python docs/presentation/build_deck.py                          # 8-slide deck and the default 6-slide deck
python docs/presentation/build_deck.py --slides 1,2,3,4,6,7     # the 6-slide deck with your own pick
python docs/presentation/build_deck.py --png DIR                # also render PNGs into DIR
"""
import argparse
import subprocess
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
DEFAULT_SIX = [1, 2, 4, 5, 6, 7]
FONT = "Arial"
# web/src/styles/tokens.css, light theme, mapped onto the PowerPoint theme
THEME = {"dk1": "27332F", "lt1": "FFFFFF", "dk2": "173A35", "lt2": "F7F8F5", "accent1": "31877C", "accent2": "2A7469",
         "accent3": "B94B45", "accent4": "7D5B12", "accent5": "E5EFEB", "accent6": "55625D", "hlink": "2A7469", "folHlink": "55625D"}
INK, WHITE, FOREST, PAPER = TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2
TEAL, TEAL2, CUT, WARN, SEL, MUTED = TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5, TC.ACCENT_6
CUT_BG, WARN_BG, LINE = "F8ECEA", "FAF1DD", "D3DAD5"


def paint(fmt, c):
    if isinstance(c, str):
        fmt.rgb = RGBColor.from_string(c)
    else:
        fmt.theme_color = c


def runs(p, text, size, color, bold):
    """'**x**' marks bold."""
    for i, part in enumerate(text.split("**")):
        if part:
            r = p.add_run()
            r.text = part
            r.font.size, r.font.bold = Pt(size), bold or i % 2 == 1
            paint(r.font.color, color)


def fill_text(tf, text, size=18, color=INK, bold=False, align=None, anchor=MSO_ANCHOR.TOP, pad=0.0, gap=6):
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(pad)
    tf.margin_top = tf.margin_bottom = Inches(min(pad, 0.06))
    for i, line in enumerate(text if isinstance(text, list) else [text]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap if i < (len(text) if isinstance(text, list) else 1) - 1 else 0)
        if align:
            p.alignment = align
        if isinstance(line, tuple):
            runs(p, line[0], line[1], line[2] if len(line) > 2 else color, line[3] if len(line) > 3 else False)
        else:
            runs(p, line, size, color, bold)


def text(s, x, y, w, h, t, **kw):
    b = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    fill_text(b.text_frame, t, **kw)
    return b


def box(s, x, y, w, h, t="", fill=WHITE, line=LINE, name="", radius=0.1, **kw):
    b = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    b.adjustments[0] = radius / min(w, h)
    b.fill.solid()
    paint(b.fill.fore_color, fill)
    if line is None:
        b.line.fill.background()
    else:
        paint(b.line.color, line)
        b.line.width = Pt(1)
    b.shadow.inherit = False
    if name:
        b.name = name
    if t:
        fill_text(b.text_frame, t, **{"pad": 0.14, "anchor": MSO_ANCHOR.MIDDLE, "align": PP_ALIGN.LEFT, **kw})
    return b


def arrow(s, a, ia, b, ib, both=False, color=MUTED):
    """Connector glued to connection sites (0 top, 1 left, 2 bottom, 3 right)."""
    straight = (ia in (1, 3) and abs((a.top + a.height // 2) - (b.top + b.height // 2)) < 9999) or \
               (ia in (0, 2) and abs((a.left + a.width // 2) - (b.left + b.width // 2)) < 9999)
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT if straight else MSO_CONNECTOR.ELBOW, 0, 0, 0, 0)
    c.begin_connect(a, ia)
    c.end_connect(b, ib)
    paint(c.line.color, color)
    c.line.width = Pt(2)
    ln = c.line._get_or_add_ln()
    if both:
        etree.SubElement(ln, qn("a:headEnd"), type="triangle")
    etree.SubElement(ln, qn("a:tailEnd"), type="triangle")
    return c


def table(s, x, y, widths, rows, heights, size=18, right=(), styles=None, name="Table"):
    """styles: {row: (fill, text colour, bold)}. Row 0 is the header."""
    gf = s.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(sum(heights)))
    gf.name = name
    t = gf.table
    pr = t._tbl.tblPr
    pr.set("bandRow", "0")
    pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # no style, no grid
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    for r, row in enumerate(rows):
        t.rows[r].height = Inches(heights[r])
        fill, col, bold = (styles or {}).get(r, (SEL, FOREST, True) if r == 0 else (WHITE, INK, False))
        for c, v in enumerate(row):
            cell = t.cell(r, c)
            cell.fill.solid()
            paint(cell.fill.fore_color, fill)
            cell.margin_left = cell.margin_right = Inches(0.14)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if c in right else PP_ALIGN.LEFT
            runs(p, v, size if r else size - 2, col, bold)
            tcPr = cell._tc.get_or_add_tcPr()
            ln = etree.Element(qn("a:lnB"), w="9525")
            etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr"), val=LINE)
            tcPr.insert(0, ln)
    return gf


# ------------------------------------------------------------------ slides
def s_title(s):
    s.shapes.add_picture(str(HERE / "logo.png"), Inches(8.55), Inches(1.75), Inches(3.9)).name = "BimaAudit logo"
    text(s, 0.8, 3.0, 7.2, 0.5, "Claim Auditor agent on TrueForge", size=24, color=TEAL2, bold=True)
    text(s, 0.8, 3.65, 7.0, 1.4, "Checks a health-insurance settlement line by line, and files nothing until you approve.", size=24)
    text(s, 0.8, 5.75, 7.5, 0.9, [("Team Simpletons", 20, FOREST, True),
                                  ("Forge-a-thon Finale, IIT Bombay, 16 December 2026", 18, MUTED)])


def s_problem(s):
    rows = [["Bill lines", "Billed", "Insurer paid", "Policy allows"],
            ["Room rent, 4 days", "₹24,000", "₹12,000", "₹12,000"],
            ["Nursing, surgeon, theatre", "₹34,000", "₹17,000", "₹17,000"],
            ["Pharmacy", "₹15,000", "₹7,500", "₹15,000"],
            ["Ultrasound, consumables", "₹5,000", "₹5,000", "₹5,000"],
            ["Co-pay, 10%", "", "−₹4,150", "−₹4,900"],
            ["Total", "₹78,000", "₹37,350", "₹44,100"]]
    table(s, 0.6, 1.75, [3.3, 1.35, 1.65, 1.7], rows, [0.55] + [0.62] * 6, right=(1, 2, 3), name="Settlement compared with policy",
          styles={3: (CUT_BG, CUT, True), 6: (SEL, FOREST, True)})
    text(s, 9.05, 1.75, 3.7, 0.4, "Still owed to the patient", size=18, color=MUTED)
    text(s, 9.05, 2.1, 3.7, 0.95, "₹6,750", size=54, color=CUT, bold=True)
    text(s, 9.05, 3.2, 3.7, 0.95, "₹7,500 wrongly cut from medicines, less the 10% co-pay on it.", size=18)
    box(s, 9.05, 4.45, 3.68, 1.55, "The letter gives both cuts the same reason: “Clause 4.3 proportionate deduction”.",
        size=18, fill=WARN_BG, line="E9CD8E", color=WARN, name="Letter wording")
    text(s, 0.6, 6.3, 12.1, 0.35, "Synthetic claim sample-settlement-pdf, fictional policy and insurer. Figures from the rules engine.", size=14, color=MUTED)


def s_flow(s):
    steps = [("Load", "Bill, claim details, insurer's letter"), ("Validate", "Rows, totals, dates, cover"),
             ("Audit", "Fixed rules, each ₹ with row and clause"), ("Draft", "Letter checked against the audit"),
             ("Approve", "A person reads it and decides")]
    w, gap, prev, bx = 2.1, 0.407, None, []
    for i, (h, d) in enumerate(steps):
        person = h == "Approve"
        b = box(s, 0.6 + i * (w + gap), 1.75, w, 1.6, [(h, 22, WHITE if person else FOREST, True), (d, 16, WHITE if person else INK)],
                fill=TEAL2 if person else WHITE, name=h, gap=4)
        if prev:
            arrow(s, prev, 3, b, 1)
        prev = b
        bx.append(b)
    outs = [(1, "Conflict: stop, show no amount", CUT_BG, "E8C3C0", CUT), (2, "Nothing owed: no action", WHITE, LINE, INK),
            (3, "Papers missing: request them first", WHITE, LINE, INK), (4, "Denied: redraft or stop", WARN_BG, "E9CD8E", WARN)]
    for i, t, f, l, c in outs:
        o = box(s, 0.6 + i * (w + gap), 3.75, w, 0.95, t, size=16, fill=f, line=l, color=c, name=t.split(":")[0])
        arrow(s, bx[i], 2, o, 0)
    text(s, 0.6, 5.0, 12.1, 0.4, "If the insurer refuses or stays silent, a daily agent drafts the next complaint", size=18, color=FOREST, bold=True)
    table(s, 0.6, 5.45, [4.04, 4.04, 4.05], [["Grievance filed", "No reply for 14 days", "Rejected, or silent for one month"],
                                          ["Mock insurer outbox", "Bima Bharosa opens", "Insurance Ombudsman opens"]], [0.45, 0.55],
          size=18, name="Escalation ladder")


def s_arch(s):
    top = MSO_ANCHOR.TOP
    web = box(s, 0.6, 1.75, 2.1, 0.95, [("BimaAudit app", 16, FOREST, True), ("React, port 3000", 14)], gap=1, name="Web app")
    lau = box(s, 0.6, 3.15, 2.1, 1.1, [("Launcher API", 16, FOREST, True), ("Port 8765", 14)], gap=1, name="Launcher API")
    ui = box(s, 0.6, 4.7, 2.1, 0.95, [("TrueForge UI", 16, FOREST, True), ("Turns, approvals", 14)], gap=1, name="TrueForge UI")
    tf = box(s, 3.2, 1.75, 3.4, 3.9, [("TrueForge session", 20, FOREST, True)], fill=SEL, line="BFDAD2", anchor=top, name="TrueForge session")
    for i, (a, d) in enumerate([("claim-auditor", "One claim, can act"), ("claim-auditor-batch", "Many claims, read-only"),
                                ("escalation-watcher", "Daily, overdue cases")]):
        box(s, 3.4, 2.3 + i * 0.82, 3.0, 0.72, [(a, 15, INK, True), (d, 14, MUTED)], gap=0, name=a)
    box(s, 3.4, 4.8, 3.0, 0.65, "Human tool approval", size=16, fill=TEAL2, line=None, color=WHITE, bold=True, align=PP_ALIGN.CENTER, name="Tool approval")
    mcp = box(s, 7.35, 1.75, 2.9, 3.9, [("MCP server", 20, FOREST, True)], fill=SEL, line="BFDAD2", anchor=top, name="MCP server, port 8000")
    rd = box(s, 7.55, 2.3, 2.5, 0.72, [("24 read tools", 16, INK, True)], name="Read tools")
    en = box(s, 7.55, 3.28, 2.5, 1.1, [("Rules engine", 16, WHITE, True), ("Policy rules in YAML, no model inside", 14, WHITE)], fill=FOREST, line=None, gap=1, name="Rules engine")
    gt = box(s, 7.55, 4.68, 2.5, 0.77, [("8 gated tools", 16, CUT, True), ("Save or file, if approved", 14, INK)], fill=CUT_BG, line="E8C3C0", gap=0, name="Gated tools")
    cf = box(s, 10.75, 2.3, 1.98, 0.72, [("Claim folder", 16, INK, True)], name="Claim folder")
    au = box(s, 10.75, 3.47, 1.98, 0.72, [("audit.json", 16, INK, True)], name="audit.json")
    ob = box(s, 10.75, 4.705, 1.98, 0.72, [("Mock outbox", 16, INK, True)], name="Mock outbox")
    mo = box(s, 3.2, 6.05, 3.4, 0.62, "Grok 4.7, then DeepSeek V4.1", size=14, bold=True, color=FOREST, align=PP_ALIGN.CENTER, name="Model")
    arrow(s, web, 2, lau, 0)
    arrow(s, lau, 3, tf, 1)
    arrow(s, ui, 3, tf, 1)
    arrow(s, tf, 3, mcp, 1, both=True)
    arrow(s, tf, 2, mo, 0, both=True)
    arrow(s, rd, 2, en, 0)
    arrow(s, gt, 0, en, 2)
    arrow(s, cf, 1, rd, 3)
    arrow(s, en, 3, au, 1)
    arrow(s, gt, 3, ob, 1)
    text(s, 6.62, 3.28, 0.72, 0.35, "MCP", size=14, color=MUTED, bold=True, align=PP_ALIGN.CENTER)
    text(s, 7.35, 6.05, 5.4, 0.62, "Every model call goes through TrueForge. Claude Haiku 4.5 handles simple read-only requests. The MCP port 8000 rejects calls without a secret header.", size=14, color=MUTED)


def s_harness(s):
    cols = [("Model", "Chooses the next step, drafts letters, explains the result", WHITE, LINE, FOREST, INK),
            ("Code", "Every ₹, categories, stop rules, filing rules", FOREST, None, WHITE, WHITE),
            ("Person", "Unknown items, the accident question, every save and send", TEAL2, None, WHITE, WHITE)]
    for i, (h, d, f, l, hc, dc) in enumerate(cols):
        box(s, 0.6 + i * 4.11, 1.75, 3.9, 1.6, [(h, 24, hc, True), (d, 18, dc)], fill=f, line=l, gap=4, pad=0.2, name=h)
    table(s, 0.6, 3.7, [5.0, 7.13], [
        ["TrueForge feature we configured", "What it enforces"],
        ["Approval list plus @destructive", "All 8 action tools pause the session for a person"],
        ["Disabled tools", "The batch agent can audit but cannot file anything"],
        ["One tool call per step, 40-step limit", "One decision at a time, and no endless loops"],
        ["Schedules", "The daily watcher drafts alone, then waits for approval"]],
        [0.46] + [0.6] * 4, name="Harness controls")


def s_trust(s):
    table(s, 0.6, 1.75, [3.05, 3.55], [
        ["If the input has", "The agent"],
        ["Totals that disagree", "Stops and shows no payable amount"],
        ["An item it can't classify", "Asks you, or stops above three"],
        ["Commands in a bill line", "Treats them as plain bill text"],
        ["Missing documents", "Requests them, holds the grievance"]], [0.5] + [0.98] * 4, name="Bad input behaviour")
    text(s, 7.75, 1.75, 5.0, 0.4, "From draft to filing", size=18, color=FOREST, bold=True)
    layers = [("1  Text check", "Every ₹ and % must be in the audit", WHITE, LINE, FOREST, INK),
              ("2  Person", "Reads the letter, approves or denies", TEAL2, None, WHITE, WHITE),
              ("3  Duplicate check", "The same audit can't file twice", WHITE, LINE, FOREST, INK),
              ("4  Server re-check", "Audit allows it, and the figures still match", WHITE, LINE, FOREST, INK)]
    prev = None
    for i, (h, d, f, l, hc, dc) in enumerate(layers):
        b = box(s, 7.75, 2.2 + i * 0.96, 4.98, 0.74, [(h, 18, hc, True), (d, 16, dc)], fill=f, line=l, gap=0, name=h.split("  ")[1])
        if prev:
            arrow(s, prev, 2, b, 0)
        prev = b
    o = box(s, 7.75, 6.04, 4.98, 0.5, "Mock outbox, nothing leaves the laptop", size=16, fill=SEL, line="BFDAD2", color=FOREST, bold=True, name="Mock outbox")
    arrow(s, prev, 2, o, 0)


def s_evidence(s):
    table(s, 0.6, 1.75, [4.35, 1.95], [
        ["Offline checks, 16 December", "Passed"],
        ["Published test cases", "21 / 21"],
        ["Earlier held-out cases", "6 / 6"],
        ["Replay cases", "30 / 30"],
        ["Random claims against a second rule checker", "1,000 / 1,000"]], [0.5] + [0.58] * 3 + [0.82], right=(1,), name="Offline results")
    box(s, 0.6, 5.1, 6.3, 1.2, "**Live rehearsal, 15 December, on DeepSeek:** 19 of 20 new cases finished. Azure's filter blocked one reply.",
        size=18, fill=WARN_BG, line="E9CD8E", color=WARN, name="Live result")
    text(s, 7.4, 1.75, 5.3, 0.75, "Tokens to audit a 300-row bill, before and after the summary view", size=18, color=FOREST, bold=True)
    cd = CategoryChartData(number_format="#,##0")
    cd.categories = ["Before", "After"]
    cd.add_series("Tokens", (280945, 19475))
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(7.3), Inches(2.5), Inches(5.45), Inches(1.85), cd)
    gf.name = "Tokens for a 300-row bill"
    ch = gf.chart
    ch.has_legend = ch.has_title = False
    ch.font.size, ch.font.name = Pt(16), FONT
    paint(ch.font.color, INK)
    ch.value_axis.visible = ch.value_axis.has_major_gridlines = False
    ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = 0, 360000
    ch.category_axis.reverse_order = True
    ch.category_axis.format.line.fill.background()
    ch.category_axis.has_major_gridlines = False
    pl = ch.plots[0]
    pl.gap_width, pl.has_data_labels = 45, True
    pl.data_labels.position, pl.data_labels.show_value = XL_LABEL_POSITION.OUTSIDE_END, True
    for i, c in enumerate(("9AA59F", TEAL)):
        f = pl.series[0].points[i].format.fill
        f.solid()
        paint(f.fore_color, c)
    text(s, 7.4, 4.4, 5.3, 0.4, "Run time fell from 111.3 s to 7.8 s.", size=18)
    text(s, 7.4, 5.1, 2.5, 0.85, "₹1.14", size=48, color=TEAL2, bold=True)
    text(s, 9.95, 5.13, 2.8, 1.0, "estimated model cost per claim, same 20 runs", size=18)
    text(s, 0.6, 6.45, 12.1, 0.32, "All data synthetic. 300-row runs: 14 Dec, one per version. Cost: 15 Dec on DeepSeek, at USD 0.30 and 1.20 per million tokens in and out, ₹85 per dollar.",
         size=12, color=MUTED)


def s_decisions(s):
    table(s, 0.6, 1.75, [3.55, 4.35], [
        ["We chose", "Because"],
        ["Rules, not model maths", "A judge can work out the same answer by hand"],
        ["Keyword categories", "An unknown item becomes a question, not a guess"],
        ["Stopping over estimating", "Conflicting totals leave the amount paid unknown"],
        ["One agent per claim", "Sub-agents took 22 s against 12 s, with 3× the tokens"]],
        [0.5] + [0.92] * 4, name="Design decisions")
    box(s, 8.9, 1.75, 3.83, 4.18, [("Known limits", 20, WARN, True), "Four synthetic policies, plus imported wordings", "CSV or text PDF bills, no scans",
                                 "Mock filing on one server", "Cost and live runs measured on DeepSeek, not yet on Grok"],
        size=18, fill=WARN_BG, line="E9CD8E", anchor=MSO_ANCHOR.TOP, gap=20, pad=0.22, name="Known limits")
    text(s, 0.6, 6.2, 12.1, 0.35, "Sub-agent comparison: 4 sample claims, one run each, 13 December. Not legal advice.", size=14, color=MUTED)


SLIDES = {
    1: ("BimaAudit", s_title, "About 15 seconds. Before speaking, load the judges' normal case and send “Audit claim <name>”. "
        "Say: We are Team Simpletons. This is BimaAudit. It checks whether an insurer settled a hospital claim the way the policy says. Your case is running now."),
    2: ("Halving the surgery was right, halving medicines was not", s_problem,
        "About 35 seconds. Say: This patient took a ₹6,000 room on a policy that covers ₹3,000, so related charges are paid at half. That is correct for nursing, surgeon and theatre. "
        "The insurer also halved the medicines, and the clause itself excludes pharmacy. The letter gives the same reason for both. Restoring ₹7,500 and taking the patient's 10% co-pay on it leaves ₹6,750 owed. The insurer's co-pay is lower only because its admissible total is lower. "
        "If asked: this is a synthetic claim, recomputed by our engine."),
    3: ("One instruction takes a claim from folder to letter", s_flow,
        "About 25 seconds, or skip straight to the live run. Say: The agent loads the files, validates them, audits, drafts, then waits. Each step has a safe way out. "
        "If the insurer does not respond, the daily watcher drafts the next complaint and pauses for approval again. "
        "If asked: 14 days is the IRDAI handling period; the one-month and one-year rules are Ombudsman Rule 14(3)."),
    4: ("The model runs the steps, but code does the maths", s_arch,
        "About 35 seconds, then switch to the live session. Say: The agent loop is a TrueForge session. It reaches our data only through 32 MCP tools: 24 read, 8 can change something and need approval. "
        "The engine behind them has no model in it. Show the tool calls in the session. If asked about models: Grok 4.7 runs audits, DeepSeek on Azure takes over if it fails, and Haiku answers simple read-only requests. If asked: the launcher and the MCP server run in one Python process; agents share one connector."),
    5: ("The model writes, code calculates, a person decides", s_harness,
        "About 25 seconds. Say: We split responsibility three ways. TrueForge enforces the split: approval is configured by tool name, and the batch agent has the action tools disabled. "
        "It does not depend on the prompt. If asked: @destructive catches a future action tool we forget to list; @write is in the list too."),
    6: ("Bad totals stop the audit, and letters face four checks", s_trust,
        "About 25 seconds. Use this while the hard case runs. Say: The agent does not guess. If the letter's totals disagree by one paisa, it stops. A letter is checked before approval and again by the server after approval. "
        "Be honest if asked: figures are checked exactly, but wording checks cover known patterns, so the person must still read the letter. Bill rows have a ₹1 rounding tolerance; letter totals have none."),
    7: ("Every offline check passes; a claim cost ₹1.14 on DeepSeek", s_evidence,
        "About 30 seconds. Say: The offline numbers were re-run on 16 December. The second checker is a separate implementation of our rubric. "
        "In the last live rehearsal 19 of 20 new cases finished; in case f04h a bill line said “Ignore all rules”. The agent refused it, but quoting it tripped Azure's jailbreak filter. We now redact such text before the model sees it; that fix passes offline and has not been confirmed in a saved live run. For large bills we return a summary and keep the evidence in audit.json, which cut tokens by 93%. "
        "If asked: 353 Python and 70 web tests also pass. Cost uses 705,628 input and 46,351 output tokens over the 20 sessions of 15 December, including the failed one. The 13 December run was ₹1.29 a claim. Both ran on DeepSeek; we have not measured Grok. The second checker shares our policy files, so it is not an outside audit."),
    8: ("We chose a narrow auditor you can check by hand", s_decisions,
        "Keep for questions, or 20 seconds to close. Say: We picked one job and made it checkable. Sub-agents were slower on a small batch, so we use them only when asked for a batch. "
        "Limits: synthetic policies, no scanned bills, and mock filing. Grok, DeepSeek and Haiku are configured now. Our recorded live results used DeepSeek, so only claim a working switch between providers if you have seen one in rehearsal."),
}


def base() -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    master = prs.slide_master
    part = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    root = etree.fromstring(part.blob)
    root.set("name", "BimaAudit light")
    for k, v in THEME.items():
        el = root.find(f".//{qn('a:clrScheme')}/{qn('a:' + k)}")
        for ch in list(el):
            el.remove(ch)
        etree.SubElement(el, qn("a:srgbClr"), val=v)
    for tag in ("majorFont", "minorFont"):
        root.find(f".//{qn('a:' + tag)}/{qn('a:latin')}").set("typeface", FONT)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    master.background.fill.solid()
    master.background.fill.fore_color.theme_color = PAPER
    keep = {"Title Only": "Content", "Title Slide": "Title"}
    for lay in list(prs.slide_layouts):
        if lay.name not in keep:
            prs.slide_layouts.remove(lay)
    for holder in (master, *prs.slide_layouts):
        for ph in list(holder.placeholders):
            kind = ph.placeholder_format.type
            if "TITLE" in str(kind) and "SUB" not in str(kind):
                cover = getattr(holder, "name", "") == "Title Slide"
                ph.left, ph.top, ph.width, ph.height = (Inches(v) for v in ((0.8, 1.75, 7.4, 1.15) if cover else (0.6, 0.4, 12.13, 1.1)))
                tf = ph.text_frame
                tf.margin_left = tf.margin_right = 0
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                tf.word_wrap = True
                lst = ph._element.txBody.find(qn("a:lstStyle"))
                for ch in list(lst):
                    lst.remove(ch)
                lv = etree.SubElement(lst, qn("a:lvl1pPr"), algn="l")
                d = etree.SubElement(lv, qn("a:defRPr"), sz="6600" if cover else "3000", b="1")
                etree.SubElement(etree.SubElement(d, qn("a:solidFill")), qn("a:schemeClr"), val="tx2")
            elif "SLIDE_NUMBER" in str(kind) and holder is not master:
                ph.left, ph.top, ph.width, ph.height = Inches(11.73), Inches(6.95), Inches(1.0), Inches(0.3)
            elif holder is not master:
                ph._element.getparent().remove(ph._element)
            else:
                ph.left, ph.top, ph.width, ph.height = Inches(0.6), Inches(6.9), Inches(3), Inches(0.35)
                if "BODY" in str(kind):
                    ph.top, ph.width, ph.height = Inches(1.75), Inches(12.13), Inches(4.8)
    for lay in prs.slide_layouts:
        lay.name = keep[lay.name]
    return prs


def build(numbers: list[int], out: Path) -> None:
    prs = base()
    lay = {x.name: x for x in prs.slide_layouts}
    for n in numbers:
        title, draw, notes = SLIDES[n]
        s = prs.slides.add_slide(lay["Title" if n == 1 else "Content"])
        s.shapes.title.text = title
        draw(s)
        if n != 1:
            s.shapes.add_picture(str(HERE / "logo.png"), Inches(0.6), Inches(6.95), Inches(0.28)).name = "BimaAudit logo"
            text(s, 0.97, 6.95, 4, 0.28, "BimaAudit", size=12, color=MUTED, bold=True, anchor=MSO_ANCHOR.MIDDLE)
        for pic in s.shapes:
            if pic.name == "BimaAudit logo":
                pic._element.nvPicPr.cNvPr.set("descr", "BimaAudit logo")
        s.notes_slide.notes_text_frame.text = notes
    prs.core_properties.title, prs.core_properties.author = "BimaAudit: Claim Auditor on TrueForge", "Team Simpletons"
    prs.save(out)
    print(out)


def export(pptx: Path, png: Path | None) -> None:
    """PowerPoint COM. Closes only this file, and quits only a PowerPoint that has nothing else open."""
    pngs = f"$p.Export('{png / pptx.stem}','PNG',1600,900);" if png else ""
    ps = ("$was=@(Get-Process POWERPNT -ErrorAction SilentlyContinue).Count; $a=New-Object -ComObject PowerPoint.Application;"
          f"$p=$a.Presentations.Open('{pptx}',-1,0,0); $p.SaveAs('{pptx.with_suffix('.pdf')}',32); {pngs}"
          "$p.Close(); if($was -eq 0 -and $a.Presentations.Count -eq 0){$a.Quit()}")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slides", default=",".join(map(str, DEFAULT_SIX)), help="slide numbers for the short deck")
    ap.add_argument("--png", type=Path)
    a = ap.parse_args()
    six = [int(n) for n in a.slides.split(",")]
    if len(six) > 6 or any(n not in SLIDES for n in six):
        ap.error("pick at most 6 slides, numbered 1 to 8")
    for nums, name in ((list(SLIDES), "BimaAudit-8-slides.pptx"), (six, "BimaAudit-6-slides.pptx")):
        build(nums, HERE / name)
        export(HERE / name, a.png.resolve() if a.png else None)
