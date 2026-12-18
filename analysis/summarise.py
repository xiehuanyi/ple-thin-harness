"""Collects per-task results of every run into results/runs.csv and prints aggregates.

Usage: python analysis/summarise.py <dir with <run>/results.json> results/runs.csv
Agent cost is recomputed from token counts at the list prices below (the judge is excluded).
"""
import csv, json, sys, statistics as st

PRICE = {  # $ per million tokens: uncached input, cache read, output
    "deepseek-v4.1-flash": (0.15, 0.003, 0.60),
    "muse-ember-1.1": (0.07, 0.002, 0.35),
}
RUNS = {  # run -> (model, protocol, repeat)
    "base1": ("deepseek-v4.1-flash", "baseline", 1),
    "base2": ("deepseek-v4.1-flash", "baseline", 2),
    "cov1": ("deepseek-v4.1-flash", "coverage", 1),
    "cov2": ("deepseek-v4.1-flash", "coverage", 2),
    "feas1": ("deepseek-v4.1-flash", "feasibility", 1),
    "muse1": ("muse-ember-1.1", "baseline", 1),
    "musecov1": ("muse-ember-1.1", "coverage", 1),
}
src, out = sys.argv[1], sys.argv[2]
rows = []
for run, (model, proto, rep) in RUNS.items():
    for t in json.load(open(f"{src}/{run}/results.json"))["tasks"]:
        tok = t.get("tokens") or {}
        i, c, o = tok.get("input", 0), tok.get("cache", 0), tok.get("output", 0)
        a, b, d = PRICE[model]
        rows.append(dict(run=run, model=model, protocol=proto, repeat=rep, task=t["id"],
                         measured=t["measured"], score=round(t["score"], 4), seconds=t["seconds"],
                         input_tokens=i, cached_tokens=c, output_tokens=o,
                         agent_cost_usd=round(((i - c) * a + c * b + o * d) / 1e6, 4)))
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def sel(run, tasks=None):
    return [r for r in rows if r["run"] == run and (tasks is None or r["task"] in tasks)]
JUD = {r["task"] for r in sel("cov1")}
CON = {r["task"] for r in sel("feas1")}
for run in RUNS:
    for name, ts in [("judged12", JUD), ("constraint8", CON), ("all", None)]:
        rs = sel(run, ts)
        if not rs or (ts and len(rs) < len(ts)): continue
        m = [r for r in rs if r["measured"]]
        print(f"{run:9s} {name:12s} n={len(m):2d} mean={st.mean(r['score'] for r in m):.3f} "
              f"cost=${sum(r['agent_cost_usd'] for r in m):.2f} hours={sum(r['seconds'] for r in m)/3600:.1f} "
              f"med_min={st.median(r['seconds'] for r in m)/60:.0f} max_frac={max(r['seconds'] for r in m)/21600:.2f}")
