"""Writes the writeup figures as HTML/SVG; render.sh turns them into PNGs with headless Chrome.

Usage: python analysis/figures.py results/runs.csv <out dir>
"""
import csv, statistics as st, sys
from collections import defaultdict

rows = list(csv.DictReader(open(sys.argv[1])))
OUT = sys.argv[2]
for r in rows:
    for k in ("score", "seconds", "agent_cost_usd"):
        r[k] = float(r[k] or 0)
    r["measured"] = r["measured"] == "True"
by = defaultdict(dict)
for r in rows:
    if r["measured"]:  # unmeasured tasks (environment never built) are handled separately
        by[r["run"]][r["task"]] = r
JUD = sorted(by["cov1"]); CON = sorted(by["feas1"])

INK, INK2, INK3, GRID = "#191919", "#5f5f5f", "#8a8a8a", "#e8e8e8"
BLUE, ORANGE, GREY, GREY2 = "#257de0", "#f47230", "#c9c9c9", "#e9e9e9"
BLUE_L, ORANGE_L = "#cce3fd", "#fde3d4"
CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Noto Sans','Liberation Sans',sans-serif;color:{INK};background:#fff;padding:36px 44px 28px}}
h1{{font-size:23px;font-weight:700;letter-spacing:-.2px;line-height:1.25}}
.sub{{font-size:15px;color:{INK2};margin-top:6px;line-height:1.4;max-width:1000px}}
.note{{font-size:12px;color:{INK3};margin-top:14px;line-height:1.45}}
svg text{{font-family:'Noto Sans','Liberation Sans',sans-serif}}
.num{{font-variant-numeric:tabular-nums}}
"""

def page(name, w, h, title, sub, svg, note=""):
    html = (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body style='width:{w}px;height:{h}px'>"
            f"<h1>{title}</h1><div class='sub'>{sub}</div>{svg}"
            + (f"<div class='note'>{note}</div>" if note else "") + "</body></html>")
    open(f"{OUT}/{name}.html", "w").write(html)
    print(name, w, h)

def T(x, y, s, size=13, fill=INK, anchor="start", weight=400, extra="", halo="none"):
    return (f"<text x='{x}' y='{y}' font-size='{size}' fill='{fill}' text-anchor='{anchor}' font-weight='{weight}' "
            f"stroke='{halo}' stroke-width='4' paint-order='stroke' stroke-linejoin='round' {extra}>{s}</text>")

def mean(run, ts):
    return st.mean(by[run][t]["score"] for t in ts)

# ---------------------------------------------------------------- 1. architecture
def architecture():
    W, H = 1112, 380
    s = [f"<svg width='{W}' height='{H}' viewBox='0 0 {W} {H}' style='margin-top:22px'>",
         "<defs><marker id='a' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' orient='auto-start-reverse'>"
         f"<path d='M0,0 L10,5 L0,10 z' fill='{INK2}'/></marker></defs>"]
    def lane(y, h, label, fill):
        s.append(f"<rect x='0' y='{y}' width='{W}' height='{h}' rx='14' fill='{fill}'/>")
        s.append(T(W - 20, y + 26, label, 12, INK2, "end", weight=700, extra="letter-spacing='1.2'"))
    lane(0, 212, "OUR CODE  ·  SERVE CONTAINER", "#f3f6fb")
    lane(236, 144, "THE BENCHMARK  ·  TASK CONTAINER", "#f6f6f4")
    def box(x, y, w, h, title, lines, accent=None, fill="#fff"):
        st_ = accent or "#d4d9e2"
        s.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='10' fill='{fill}' stroke='{st_}' stroke-width='{2 if accent else 1.2}'/>")
        s.append(T(x + 16, y + 28, title, 15, INK, weight=700))
        for i, l in enumerate(lines):
            s.append(T(x + 16, y + 52 + i * 20, l, 13, INK2))
    def arrow(x1, y1, x2, y2, label="", lx=None, ly=None, dash=False):
        d = " stroke-dasharray='5 4'" if dash else ""
        s.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{INK2}' stroke-width='1.5' marker-end='url(#a)'{d}/>")
        if label:
            s.append(T(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2 - 8, label, 12, INK2, "middle"))
    s.append(f"<rect x='24' y='48' width='250' height='140' rx='10' fill='#fff'/>")
    s.append(f"<rect x='32' y='110' width='234' height='24' rx='5' fill='{ORANGE_L}'/>")
    box(24, 48, 250, 140, "Harness", ["writes the system note", "", "", "streams logs and usage"], fill="none")
    s.append(T(40, 127, "+ one protocol paragraph (switch)", 13, INK, weight=700))
    box(360, 48, 290, 140, "Pi agent loop", ["one model, one conversation", "retries, context compaction", "thinking effort: max"])
    box(760, 48, 326, 140, "Model API", ["OpenAI-compatible endpoint", "DeepSeek V4.1 Flash or Muse Ember 1.1", "identical harness code for both"])
    box(24, 284, 250, 76, "Task + project record", ["instruction, drawings, specs, data"])
    box(360, 284, 290, 76, "Tools execute here", ["read, write, edit, bash, MCP apps"])
    box(760, 284, 326, 76, "Deliverable → grader", ["checks, rubric judge, or constraint score"])
    arrow(274, 118, 358, 118)
    arrow(650, 104, 758, 104, "request", 704, 94)
    arrow(758, 134, 652, 134, "tool calls", 704, 156)
    arrow(505, 188, 505, 282, "via relay", 545, 228)
    arrow(110, 284, 110, 190, "instruction", 156, 228)
    arrow(650, 322, 758, 322, "files", 704, 312)
    s.append("</svg>")
    page("architecture", 1200, 540, "The harness is a thin bridge around one agent loop",
         "Every experiment in this writeup changes a single paragraph of the system note (highlighted). "
         "Nothing else differs between runs, so any score difference has one candidate cause.", "".join(s))

# ---------------------------------------------------------------- 2. failure breakdown (29 dev tasks, DS baseline run 1)
def failure():
    b = by["base1"]
    ALL = sorted(b) + ["solar-supplemental-review", "pre-application-capacity-response"]
    nodel = ["data-hall-mep-routing", "data-hall-mep-routing-offset", "data-center-site-model"]
    unb = ["solar-supplemental-review", "pre-application-capacity-response"]
    other = [t for t in b if t not in JUD + CON + nodel]
    lost = lambda ts: sum(1 - (b[t]["score"] if t in b else 0) for t in ts)
    earned = sum(r["score"] for r in b.values())
    groups = [
        ("Rubric findings missing or wrong", JUD, True, "57% of the lost weight was never stated; 25% was stated wrongly"),
        ("Hard-constraint gate failed", CON, True, f"gate failed on 7 of 8 tasks; any hard violation caps an item at 0.4"),
        ("No usable deliverable", nodel, False, "routing left unfinished (38,226 clashes); a site model with no building in it"),
        ("Environment never built", unb, False, "our infrastructure; task images not built within the 3,600 s limit"),
        ("Other checks", other, False, "frame method, foundation, cable sizing; review corrections"),
    ]
    W = 1112; x0 = 290; bw = 300; sc = bw / 12.0
    s = [f"<svg width='{W}' height='440' style='margin-top:18px'>"]
    # header: earned of 29
    s.append(T(0, 22, "Points earned", 13, INK2))
    s.append(T(0, 50, f"{earned:.1f} <tspan font-size='16' fill='{INK2}' font-weight='400'>of 29</tspan>", 30, INK, weight=700))
    tot = 29; L = 1112 - 200
    s.append(f"<rect x='200' y='26' width='{L}' height='18' rx='9' fill='{GREY2}'/>")
    s.append(f"<rect x='200' y='26' width='{L * earned / tot:.1f}' height='18' rx='9' fill='{BLUE}'/>")
    s.append(T(200 + L * earned / tot + 10, 40, f"mean score {earned / tot:.3f} over 29 tasks", 13, INK2))
    y = 104
    s.append(T(0, y - 18, "FAILURE MODE", 11, INK3, weight=700, extra="letter-spacing='1'"))
    s.append(T(x0, y - 18, "POINTS LOST", 11, INK3, weight=700, extra="letter-spacing='1'"))
    s.append(T(x0 + bw + 60, y - 18, "WHAT HAPPENED", 11, INK3, weight=700, extra="letter-spacing='1'"))
    for g, ts, hi, why in groups:
        l = lost(ts)
        s.append(T(0, y + 16, g, 15, INK, weight=700 if hi else 400))
        s.append(T(0, y + 36, f"{len(ts)} tasks", 12, INK3))
        s.append(f"<rect x='{x0}' y='{y}' width='{len(ts) * sc:.1f}' height='24' rx='4' fill='{GREY2}'/>")
        s.append(f"<rect x='{x0}' y='{y}' width='{l * sc:.1f}' height='24' rx='4' fill='{ORANGE if hi else GREY}'/>")
        s.append(T(x0 + l * sc + 8, y + 17, f"{l:.1f}", 14, INK, weight=700, extra="class='num'"))
        a, _, b2 = why.partition("; ")
        s.append(T(x0 + bw + 60, y + 10, a + (";" if b2 else ""), 13, INK2))
        if b2: s.append(T(x0 + bw + 60, y + 29, b2, 13, INK2))
        y += 62
    s.append(f"<rect x='{x0}' y='{y + 2}' width='12' height='12' rx='2' fill='{GREY2}'/>")
    s.append(T(x0 + 18, y + 13, "light track = points available in that group", 12, INK3))
    s.append("</svg>")
    page("failure_breakdown", 1200, 640, "Two scoring rules account for two thirds of the lost points",
         "DeepSeek V4.1 Flash baseline on all 29 dev tasks, each task grouped by its dominant failure. "
         "The two orange groups are the ones our protocols target.", "".join(s),
         "Rubric split from a keyword classification of the judge's per-criterion notes. Judge: DeepSeek V4.1 Flash, not the official judge.")

# ---------------------------------------------------------------- 3. circular vs independent check
def circular():
    W, H = 1112, 430
    s = [f"<svg width='{W}' height='{H}' viewBox='0 0 {W} {H}' style='margin-top:20px'>",
         "<defs><marker id='b' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' orient='auto-start-reverse'>"
         f"<path d='M0,0 L10,5 L0,10 z' fill='{INK2}'/></marker></defs>"]
    def node(x, y, w, label, sub="", fill="#fff", stroke="#cfd5de", bold=True):
        s.append(f"<rect x='{x}' y='{y}' width='{w}' height='56' rx='9' fill='{fill}' stroke='{stroke}' stroke-width='1.3'/>")
        s.append(T(x + w / 2, y + (25 if sub else 34), label, 14, INK, "middle", 700 if bold else 400))
        if sub: s.append(T(x + w / 2, y + 44, sub, 12, INK2, "middle"))
    def ar(x1, y1, x2, y2, lab="", lx=0, ly=0, col=INK2, dash=False):
        d = " stroke-dasharray='5 4'" if dash else ""
        s.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{col}' stroke-width='1.5' marker-end='url(#b)'{d}/>")
        if lab: s.append(T(lx, ly, lab, 12, INK2, "middle"))
    for px, head, kind in [(0, "WHAT THE AGENT DID", "agent"), (580, "WHAT AN ENGINEERING CHECK DOES", "eng")]:
        s.append(f"<rect x='{px}' y='0' width='532' height='{H}' rx='14' fill='{'#fbf3ee' if kind == 'agent' else '#f1f5fb'}'/>")
        s.append(T(px + 22, 30, head, 12, INK2, weight=700, extra="letter-spacing='1.2'"))
        node(px + 22, 58, 170, "Project documents", "drawings, specs, codes")
        node(px + 22, 168, 170, "Designer's model", "code + numbers read")
        node(px + 22, 278, 170, "Deliverable")
        ar(px + 107, 114, px + 107, 166)
        ar(px + 107, 224, px + 107, 276)
        if kind == "agent":
            s.append(f"<circle cx='{px + 210}' cy='141' r='11' fill='{ORANGE}'/>")
            s.append(T(px + 210, 146, "!", 14, "#fff", "middle", 700))
            s.append(T(px + 228, 138, "a misreading enters here", 12, INK, weight=700))
            s.append(T(px + 228, 154, "(wrong case, wrong count, cheaper rule)", 12, INK2))
            node(px + 330, 168, 180, "Checker", "imports the same model", "#fff", ORANGE)
            ar(px + 194, 196, px + 328, 196, "", )
            s.append(T(px + 262, 188, "reuses", 12, INK2, "middle"))
            ar(px + 194, 306, px + 360, 226, "", dash=True)
            s.append(T(px + 330, 282, "checks files", 12, INK2, "middle"))
            s.append(f"<rect x='{px + 330}' y='330' width='180' height='60' rx='9' fill='#fff' stroke='#cfd5de'/>")
            s.append(T(px + 420, 356, "\u201cERRORS 0\u201d", 15, INK, "middle", 700))
            s.append(T(px + 420, 376, "grader: hard check fails", 12, ORANGE, "middle", 700))
            ar(px + 420, 224, px + 420, 328)
        else:
            node(px + 330, 58, 180, "Checker", "starts from the documents", "#fff", BLUE)
            ar(px + 194, 86, px + 328, 86)
            s.append(T(px + 262, 78, "re-reads", 12, INK2, "middle"))
            ar(px + 420, 114, px + 420, 328)
            ar(px + 194, 306, px + 328, 360)
            s.append(T(px + 262, 318, "compares", 12, INK2, "middle"))
            s.append(f"<rect x='{px + 330}' y='330' width='180' height='60' rx='9' fill='#fff' stroke='#cfd5de'/>")
            s.append(T(px + 420, 356, "disagreement found", 15, INK, "middle", 700))
            s.append(T(px + 420, 376, "+ margin on every limit", 12, BLUE, "middle", 700))
    s.append("</svg>")
    page("circular_check", 1200, 600, "The agent's checker could only confirm its own reading",
         "In 7 of 8 constraint tasks the feasibility protocol produced a checker that reported zero errors while the grader's hard checks failed. "
         "Every checker imported the design's own code or data, so a misreading of the documents passed straight through.", "".join(s))

# ---------------------------------------------------------------- 4. score vs cost + time used
def score_cost():
    W = 1112; ph = 330
    s = [f"<svg width='{W}' height='420' style='margin-top:16px'>"]
    # left panel: per-task agent cost vs mean score, 12 judged tasks
    X0, Y0, PW = 70, 30, 560
    xmin, xmax, ymin, ymax = 0.0, 0.12, 0.40, 0.58
    fx = lambda v: X0 + (v - xmin) / (xmax - xmin) * PW
    fy = lambda v: Y0 + ph - (v - ymin) / (ymax - ymin) * ph
    for v in [0.42, 0.46, 0.50, 0.54, 0.58]:
        s.append(f"<line x1='{X0}' x2='{X0 + PW}' y1='{fy(v)}' y2='{fy(v)}' stroke='{GRID}'/>")
        s.append(T(X0 - 10, fy(v) + 4, f"{v:.2f}", 12, INK3, "end", extra="class='num'"))
    for v in [0, 0.03, 0.06, 0.09, 0.12]:
        s.append(T(fx(v), Y0 + ph + 22, f"${v:.2f}", 12, INK3, "middle", extra="class='num'"))
    s.append(T(X0 + PW / 2, Y0 + ph + 48, "agent cost per task at list price (12 judged tasks)", 13, INK2, "middle"))
    s.append(T(X0 - 56, Y0 + ph / 2, "mean score", 13, INK2, "middle", extra=f"transform='rotate(-90 {X0 - 56} {Y0 + ph / 2})'"))
    cfg = [("DeepSeek", BLUE, ["base1", "base2"], ["cov1", "cov2"]), ("Muse Ember", ORANGE, ["muse1"], ["musecov1"])]
    for name, col, br, cr in cfg:
        pts = {}
        for k, runs in [("b", br), ("c", cr)]:
            xs = [sum(by[r][t]["agent_cost_usd"] for t in JUD) / 12 for r in runs]
            ys = [mean(r, JUD) for r in runs]
            for x, y in zip(xs, ys):
                if len(runs) > 1:
                    s.append(f"<circle cx='{fx(x)}' cy='{fy(y)}' r='5' fill='{col}' opacity='.28'/>")
            pts[k] = (st.mean(xs), st.mean(ys))
        (bx, byy), (cx, cy) = pts["b"], pts["c"]
        s.append(f"<line x1='{fx(bx)}' y1='{fy(byy)}' x2='{fx(cx)}' y2='{fy(cy)}' stroke='{col}' stroke-width='2'/>")
        s.append(f"<circle cx='{fx(bx)}' cy='{fy(byy)}' r='8' fill='#fff' stroke='{col}' stroke-width='2.5'/>")
        s.append(f"<circle cx='{fx(cx)}' cy='{fy(cy)}' r='8' fill='{col}' stroke='#fff' stroke-width='2'/>")
        s.append(T(fx(cx) + 14, fy(cy) - 4, f"{name} + coverage", 13, INK, weight=700))
        s.append(T(fx(cx) + 14, fy(cy) + 13, f"{cy:.3f}  (+{cy - byy:.3f})", 12, INK2, extra="class='num'"))
        s.append(T(fx(bx) + 14, fy(byy) + 18, f"{name} baseline  {byy:.3f}", 12, INK2))
    s.append(T(X0, Y0 - 12, "Coverage protocol: + score for +12–30% agent cost", 14, INK, weight=700))
    # right panel: share of the 6 h budget used, DS baseline, 27 tasks
    X1, PW1 = 730, 360
    s.append(T(X1, Y0 - 12, "Share of the 6-hour budget used", 14, INK, weight=700))
    fx1 = lambda v: X1 + v * PW1
    for v in [0, .25, .5, .75, 1]:
        s.append(f"<line x1='{fx1(v)}' x2='{fx1(v)}' y1='{Y0}' y2='{Y0 + ph}' stroke='{GRID}'/>")
        s.append(T(fx1(v), Y0 + ph + 22, f"{int(v * 100)}%", 12, INK3, "middle"))
    rowsy = [("Judged tasks", JUD, 90), ("Constraint tasks", CON, 190), ("Other tasks", [t for t in by["base1"] if t not in JUD + CON], 290)]
    for lab, ts, yy in rowsy:
        s.append(T(X1, Y0 + yy - 30, lab, 12, INK2))
        for i, t in enumerate(sorted(ts)):
            if t not in by["base1"]: continue
            v = by["base1"][t]["seconds"] / 21600
            jit = ((i * 37) % 11 - 5) * 2.4
            s.append(f"<circle cx='{fx1(v)}' cy='{Y0 + yy + jit}' r='5.5' fill='{BLUE}' stroke='#fff' stroke-width='1.5'/>")
    s.append(T(X1 + PW1 / 2, Y0 + ph + 48, "DeepSeek baseline, one dot per task", 13, INK2, "middle"))
    s.append("</svg>")
    page("score_vs_cost", 1200, 600, "Score is limited by when the agent decides it is done, not by budget",
         "Left: the coverage protocol moves both models up for a small increase in cost (open = baseline, filled = coverage; faded = single runs). "
         "Right: no task used more than 30% of its time budget; on judged tasks the agent stopped within 8%.", "".join(s),
         "Cost recomputed from token counts at list price, judge excluded. DeepSeek: 2 runs per arm; Muse Ember: 1 run per arm.")

# ---------------------------------------------------------------- 5. run-to-run noise
def noise():
    W = 1112
    order = sorted(JUD, key=lambda t: -abs(by["base1"][t]["score"] - by["base2"][t]["score"]))
    s = [f"<svg width='{W}' height='470' style='margin-top:16px'>"]
    X0, PW, Y0, rh = 290, 420, 40, 31
    fx = lambda v: X0 + v * PW
    s.append(T(0, 18, "Same configuration, run twice (DeepSeek baseline)", 14, INK, weight=700))
    for v in [0, .25, .5, .75, 1]:
        s.append(f"<line x1='{fx(v)}' x2='{fx(v)}' y1='{Y0 - 6}' y2='{Y0 + rh * 12}' stroke='{GRID}'/>")
        s.append(T(fx(v), Y0 + rh * 12 + 20, f"{v:.2f}", 12, INK3, "middle"))
    for i, t in enumerate(order):
        a, b = by["base1"][t]["score"], by["base2"][t]["score"]
        y = Y0 + i * rh + 12
        s.append(T(X0 - 14, y + 4, t, 13, INK2, "end"))
        s.append(f"<line x1='{fx(min(a, b))}' x2='{fx(max(a, b))}' y1='{y}' y2='{y}' stroke='{BLUE}' stroke-width='3' opacity='.35'/>")
        s.append(f"<circle cx='{fx(a)}' cy='{y}' r='6' fill='#fff' stroke='{BLUE}' stroke-width='2'/>")
        s.append(f"<circle cx='{fx(b)}' cy='{y}' r='6' fill='{BLUE}'/>")
    s.append(f"<circle cx='{X0}' cy='{Y0 + rh * 12 + 44}' r='6' fill='#fff' stroke='{BLUE}' stroke-width='2'/>")
    s.append(T(X0 + 12, Y0 + rh * 12 + 48, "run 1", 12, INK2))
    s.append(f"<circle cx='{X0 + 70}' cy='{Y0 + rh * 12 + 44}' r='6' fill='{BLUE}'/>")
    s.append(T(X0 + 82, Y0 + rh * 12 + 48, "run 2", 12, INK2))
    # right: effect estimate
    X1 = 800; PW1 = 280
    d1 = mean("cov1", JUD) - mean("base1", JUD)
    d2 = st.mean([(by["cov1"][t]["score"] + by["cov2"][t]["score"] - by["base1"][t]["score"] - by["base2"][t]["score"]) / 2 for t in JUD])
    diffs = [(by["cov1"][t]["score"] + by["cov2"][t]["score"] - by["base1"][t]["score"] - by["base2"][t]["score"]) / 2 for t in JUD]
    se = st.stdev(diffs) / len(diffs) ** 0.5
    fx1 = lambda v: X1 + (v + 0.02) / 0.16 * PW1
    s.append(T(X1, 18, "Coverage effect, as we measured it", 14, INK, weight=700))
    for v in [0, .05, .10]:
        for yy in (85, 175):
            s.append(f"<line x1='{fx1(v)}' x2='{fx1(v)}' y1='{yy - 14}' y2='{yy + 14}' stroke='{GRID if v else INK3}'/>")
        s.append(T(fx1(v), 250, f"{v:+.2f}" if v else "0", 12, INK3, "middle"))
    for yy, lab, v, e in [(85, "after 1 run per arm", d1, None), (175, "after 2 runs per arm", d2, se)]:
        s.append(T(X1 + 4, yy - 22, lab, 12, INK2, halo="#fff"))
        if e:
            s.append(f"<line x1='{fx1(v - 2 * e)}' x2='{fx1(v + 2 * e)}' y1='{yy}' y2='{yy}' stroke='{BLUE}' stroke-width='3' opacity='.4'/>")
        s.append(f"<circle cx='{fx1(v)}' cy='{yy}' r='7' fill='{BLUE}'/>")
        s.append(T(fx1(v), yy + 26, f"{v:+.3f}" + (f" ± {2 * e:.3f}" if e else ""), 13, INK, "middle", 700, "class='num'"))
    s.append(T(X1, 290, "Bar: ±2 standard errors over 12 tasks.", 12, INK3))
    s.append(T(X1, 308, "One run per arm overstated the effect 1.7×.", 12, INK3))
    s.append("</svg>")
    md = st.mean(abs(by[a][t]["score"] - by[b][t]["score"]) for a, b in [("base1", "base2"), ("cov1", "cov2")] for t in JUD)
    page("noise", 1200, 640, f"A single run cannot tell a protocol from luck",
         f"Identical configurations differ by {md:.2f} per task on average between two runs (largest: 0.42). "
         "Only the 12-task mean of repeated runs separates the coverage protocol from noise, and only just.", "".join(s))

architecture(); failure(); circular(); score_cost(); noise()
