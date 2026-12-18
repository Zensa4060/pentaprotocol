"""Pick the holder's trap cell per bot from the census. Fixed in advance: best group of mirror-image cells by
holder wins + half draws (both move orders pooled), then the best cell inside that group."""
import glob, json, sys
import pandas as pd
D = pd.concat(pd.read_csv(f) for f in glob.glob(sys.argv[1] + "/B6-TB-ALL*.csv"))
D["score"] = [1.0 if r == h + "_win" else .5 if r == "draw" else 0.0 for r, h in zip(D.result, D.x_holder)]
assert D.result.isin(["P1_win", "P2_win", "draw"]).all()
def group(c):
    a, b = ord(c[0]) - 65, int(c[1:]) - 1
    return tuple(sorted((min(a, 5 - a), min(b, 5 - b))))
D["group"] = D.x_trap.map(group)
out = {}
for s, d in D.groupby("strength"):
    assert len(d) == 1800, (s, len(d))
    g = d.groupby("group").score.agg(["mean", "size"]); best = g["mean"].idxmax()
    c = d[d.group == best].groupby("x_trap").score.mean().sort_index()
    out[s] = [int(c.idxmax()[1:]) - 1, ord(c.idxmax()[0]) - 65]
    print(s, g.round(3).to_dict()["mean"], "best group", best, c.round(3).to_dict(), "->", c.idxmax())
json.dump(out, open("results/chosen_cell.json", "w"))
