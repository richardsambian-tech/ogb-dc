"""Integer test for the v0.4 CCGT commitment (PA-D11): brackets the cost of whole-unit commitment.

Plant fixed at 2 x 50 MW. Three linear programs, no branch-and-bound:
  1. Lower bound: the v0.4 linear relaxation with P_GT fixed at 100 MW (committed capacity continuous).
  2. Upper bounds: committed capacity fixed, hour by hour, to a whole number of 50 MW units obtained by
     rounding the turbine output of step 1, then every other variable re-optimized. Each is a feasible
     whole-unit schedule, so its cost is an upper bound on the true integer optimum.
     Rule A: units = ceil(output / 50) whenever output > 0.
     Rule B: as A, but hours with output below half the unit minimum load are switched off.
The true optimum of the integer model lies between the lower bound and the best upper bound.

Usage: python paperA_v04_integer_test.py --label b100 --beta 1.0 --cap 0.10 --out integer_test_v04.jsonl
"""
import argparse, json
import numpy as np
import paperA_proto_v04 as v4

p = argparse.ArgumentParser()
p.add_argument("--label", required=True); p.add_argument("--beta", type=float, default=1.0)
p.add_argument("--cap", type=float, required=True); p.add_argument("--no-h2-turbine", action="store_true")
p.add_argument("--premium", type=float, default=None); p.add_argument("--minload", type=float, default=0.20)
p.add_argument("--start-cost", type=float, default=v4.START_COST_BASE)
p.add_argument("--units", type=int, default=2); p.add_argument("--out", default=None)
a = p.parse_args()
if a.premium is None: a.premium = 0.0 if a.no_h2_turbine else 0.05
U, PGT = v4.UNIT_MW, v4.UNIT_MW * a.units

def model():
    m = v4.build(a.beta, a.premium, not a.no_h2_turbine, 2.0, 10.0, a.minload, a.start_cost, "off", 0.0, "profiles_2014.csv")
    m["lb"] = np.zeros(m["N"]); m["lb"][v4.K_GT] = PGT; m["ub"][v4.K_GT] = PGT
    return m

cap_t = lambda m: a.cap * 876000 * m["CO2"]
def emit(step, res):
    line = json.dumps(dict(case=a.label, cap_pct=round(a.cap * 100, 1), units=a.units, step=step, **res))
    print(line, flush=True)
    if a.out:
        with open(a.out, "a") as f: f.write(line + "\n")

m = model(); lb = v4.solve(m, cap_t(m)); emit("lower_bound_relaxed", lb)
T, blk = m["T"], m["blk"]
g = m["x"][blk(v4.GN):blk(v4.GN) + T] + m["x"][blk(v4.GH):blk(v4.GH) + T]
rules = {"upper_bound_rule_A": np.where(g > 1e-3, np.ceil(g / U - 1e-9), 0),
         "upper_bound_rule_B": np.where(g >= 0.5 * a.minload * U, np.ceil(g / U - 1e-9), 0)}
for name, n in rules.items():
    n = np.clip(n, 0, a.units)
    m2 = model()
    m2["lb"][blk(v4.CM):blk(v4.CM) + T] = U * n; m2["ub"][blk(v4.CM):blk(v4.CM) + T] = U * n
    res = v4.solve(m2, cap_t(m2))
    res["unit_starts"] = int(np.maximum(n - np.roll(n, 1), 0).sum()); res["unit_hours_on"] = int(n.sum())
    emit(name, res)
