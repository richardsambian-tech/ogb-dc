"""Paper A prototype LP v0.5.

Changes from v0.4 (each can be switched back for regression tests):

1. All cost inputs are converted to one reporting dollar year (2025$) with the BEA GDP implicit
   price deflator. Each input keeps its source value and source dollar year in the COST table below.
   --dollars source runs every input in its source-year dollars, as v0.3 did.
   --dollars v04 reproduces v0.4: source-year dollars for everything except the start cost (2025$).
   Three inputs have no source dollar year (fuel-cell CAPEX, hydrogen-storage CAPEX and fixed O&M);
   their entered values are taken as 2025$ (see the workbook, rows C1, S1, S2).
   --source-year ID=YEAR changes the source year of one input, for sensitivity runs.

2. N+1 firm-capacity reserve, still OFF by default (--reserve off). Two forms can be switched on:
   --reserve unit   turbine units have a fixed size (--unit-mw, default 50). After the loss of the
                    largest unit, turbine + fuel cell + credit x battery power must cover the load:
                        P_GT + P_FC + credit*P_B >= L + min(unit, P_GT)
                    The min() is handled exactly by solving two linear programs and keeping the cheaper:
                    branch a (P_GT >= unit, right-hand side L + unit) and
                    branch b (P_GT <= unit, the whole turbine is the largest unit: P_FC + credit*P_B >= L).
   --reserve count  the turbine plant has a fixed number of equal units (--n-units, default 2):
                        (1 - 1/N)*P_GT + P_FC + credit*P_B >= L
   In both forms the turbine gets no firm credit when it cannot run at all
   (0% CO2 cap with no hydrogen firing or with a blend limit below 100%).
   The battery credit defaults to 0. Wind and solar get no firm credit.
   Every run also reports how far its design is from each form (n1_gap_unit_MW, n1_gap_count_MW).

Everything else is identical to v0.4 (battery power and energy as separate variables, CCGT minimum
load with start cost as a linear relaxation of unit commitment, hydrogen-capable CCGT with blend limit).

Usage:
  python paperA_proto_v05.py --label b100 --beta 1.0 --cap 0.10
  python paperA_proto_v05.py --label b100 --beta 1.0 --cap 0.10 --reserve unit
  python paperA_proto_v05.py --label reg_noH2T --no-h2-turbine --cap 0.10 --dollars source --dur-min 4 --dur-max 4 --minload 0 --start-cost 0
"""
import argparse, json, time
import numpy as np, pandas as pd, scipy.sparse as sp
from scipy.optimize import linprog

# BEA GDP implicit price deflator, annual, 2017 = 100 (NIPA Table 1.1.9, via FRED series A191RD3A086NBEA)
DEFLATOR = {2011: 91.481, 2022: 118.026, 2023: 122.451, 2024: 125.587, 2025: 128.893}
REPORT_YEAR = 2025

# Cost inputs: workbook ID -> (source value, source dollar year). None = entered value taken as 2025$.
COST = {
    "W1": (1626.0, 2024),   # wind CAPEX, $/kW (AEO2025 Table 3)
    "W2": (43.0, 2023),     # wind fixed O&M, $/kW-yr (ATB 2025, which is in 2023$)
    "P1": (1379.0, 2024),   # solar CAPEX, $/kWac (AEO2025 Table 3)
    "P2": (22.9, 2024),     # solar fixed O&M, $/kWac-yr
    "B1a": (241.0, 2024),   # battery CAPEX, energy component, $/kWh (Cole et al. 2025)
    "B1b": (372.0, 2024),   # battery CAPEX, power component, $/kW
    "B2": (13.0, 2024),     # battery fixed O&M at 4 h, $/kWh-yr
    "E1": (2000.0, 2022),   # electrolyzer CAPEX, $/kW (DOE Record 24005)
    "E2": (45.0, 2022),     # electrolyzer fixed O&M, $/kW-yr
    "S1": (15.0, None),     # hydrogen storage CAPEX, $/kWh-H2 (source year not known)
    "S2": (0.18, None),     # hydrogen storage fixed O&M, $/kWh-yr (source year not known)
    "C1": (1500.0, None),   # fuel-cell CAPEX, $/kW (rounded up from 1,352 $/kW in 2022$ = 1,476 in 2025$)
    "C3a": (7.03, 2022),    # fuel-cell fixed O&M, $/kW-yr (Reznicek et al. 2026)
    "C3b": (1.27, 2022),    # fuel-cell variable O&M, $/MWh
    "G1": (1100.0, 2023),   # CCGT CAPEX, $/kW (EIA / Sargent & Lundy)
    "G2": (15.0, 2023),     # CCGT fixed O&M, $/kW-yr
    "G3": (3.4, 2023),      # CCGT variable O&M, $/MWh
    "G5": (4.5, 2025),      # natural gas price, $/MMBtu
    "G9": (55.0, 2011),     # CCGT warm-start cost, $/MW started (NREL / Intertek APTECH 2012)
}
BATT_4H_CAPEX = 334.0       # $/kWh at 4 h = B1a + B1b / 4 (source values); used only to split the fixed O&M


def model_costs(dollars, source_year=None):
    """Return {ID: model value}.

    dollars = '2025'   all inputs converted to 2025$ (v0.5 base)
              'source' no conversion, every input in its source-year dollars (v0.3)
              'v04'    source-year dollars except the start cost G9, which is in 2025$ (v0.4)
    """
    years = {k: y for k, (_, y) in COST.items()}
    years.update(source_year or {})
    out = {}
    for k, (v, _) in COST.items():
        y = years[k]
        convert = y is not None and (dollars == "2025" or (dollars == "v04" and k == "G9"))
        num, den = (DEFLATOR[REPORT_YEAR], DEFLATOR[y]) if convert else (1.0, 1.0)
        out[k] = v * num / den
    return out


L, RATE = 100.0, 0.07
crf = lambda n: RATE * (1 + RATE) ** n / ((1 + RATE) ** n - 1)

# hourly variable blocks
W, S, BC, BD, SOC, EL, H, FC, GN, GH, CM, SU = range(12)
NB = 12
# capacity variables
K_W, K_PV, K_BE, K_EL, K_HS, K_FC, K_GT, K_BP = range(8)
NC = 8


def build(beta, premium, h2_turbine, dur_min, dur_max, minload, start_cost, profiles, C,
          reserve="off", branch="a", unit_mw=50.0, n_units=2, batt_credit=0.0, gt_firm=True):
    d = pd.read_csv(profiles)
    CFs, CFw = d.SolarCF.values, d.WindCF.values
    T = len(d)

    # annualized capacity costs, $/MW-yr or $/MWh-yr
    # the fixed O&M is a share of CAPEX, so it is split like the CAPEX (source-value ratio, same dollar year)
    fom_e = C["B2"] * COST["B1a"][0] / BATT_4H_CAPEX    # $/kWh-yr
    fom_p = C["B2"] * COST["B1b"][0] / BATT_4H_CAPEX    # $/kW-yr
    cap = np.zeros(NC)
    cap[K_W] = (C["W1"] * crf(25) + C["W2"]) * 1000
    cap[K_PV] = (C["P1"] * crf(30) + C["P2"]) * 1000
    cap[K_BE] = (C["B1a"] * crf(15) + fom_e) * 1000
    cap[K_BP] = (C["B1b"] * crf(15) + fom_p) * 1000
    cap[K_EL] = (C["E1"] * crf(20) + C["E2"]) * 1000
    cap[K_HS] = (C["S1"] * crf(30) + C["S2"]) * 1000
    cap[K_FC] = (C["C1"] * crf(20) + C["C3a"]) * 1000
    cap[K_GT] = (C["G1"] * (1 + premium) * crf(30) + C["G2"]) * 1000

    HR = 6226; FUEL = HR / 1000 * C["G5"]; VOM = C["G3"]; CO2 = 53.06 * HR / 1e6
    etaT = 3412 / (HR / 1.108)
    VFC = 0.63 * C["C1"] * 1000 / 25000 + C["C3b"]; VEL = 0.11 * C["E1"] * 1000 / 40000
    eb = np.sqrt(0.85); eel, efc = 0.60, 0.48; COMP = 2.2 / 33.33 * eel

    N = NC + NB * T
    blk = lambda k: NC + k * T
    c = np.zeros(N); c[:NC] = cap
    for k, v in [(GN, FUEL + VOM), (GH, VOM), (FC, VFC), (EL, VEL), (SU, start_cost)]:
        c[blk(k):blk(k) + T] = v

    I = sp.identity(T, format="csr"); o = np.ones(T)
    Z = sp.csr_matrix((T, T))

    def row(b, capcols=()):
        M = sp.hstack([sp.csr_matrix((T, NC))] + [b.get(k, Z) for k in range(NB)], format="csr")
        for j, v in capcols:
            M = M + sp.csr_matrix((v * o if np.isscalar(v) else v, (np.arange(T), np.full(T, j))), shape=(T, N))
        return M

    def caprow(coefs):
        r = np.zeros(N)
        for j, v in coefs.items(): r[j] = v
        return sp.csr_matrix(r)

    nxt = sp.csr_matrix((o, (np.arange(T), (np.arange(T) + 1) % T)), shape=(T, T))   # picks x(t+1)
    prv = sp.csr_matrix((o, (np.arange(T), (np.arange(T) - 1) % T)), shape=(T, T))   # picks x(t-1)

    Aeq = sp.vstack([
        row({W: I, S: I, BD: I, FC: I, GN: I, GH: I, BC: -I, EL: -(1 + COMP) * I}),          # C1 energy balance
        row({SOC: nxt - I, BC: -eb * I, BD: (1 / eb) * I}),                                    # C3 battery
        row({H: nxt - I, EL: -eel * I, FC: (1 / efc) * I, GH: (1 / etaT) * I}),                # C5 hydrogen
    ])
    beq = np.concatenate([np.full(T, L), np.zeros(2 * T)])

    rows = [
        row({W: I}, [(K_W, -CFw)]), row({S: I}, [(K_PV, -CFs)]),                               # C2
        row({BC: I}, [(K_BP, -1.0)]), row({BD: I}, [(K_BP, -1.0)]),                            # battery power
        row({SOC: I}, [(K_BE, -0.95)]), row({SOC: -I}, [(K_BE, 0.20)]),                        # SOC limits
        row({EL: I}, [(K_EL, -1.0)]),                                                          # C4
        row({H: I}, [(K_HS, -0.95)]), row({H: -I}, [(K_HS, 0.10)]),                            # H2 inventory limits
        row({FC: I}, [(K_FC, -1.0)]),                                                          # C6
    ]
    ub = np.full(N, np.inf)
    use_uc = minload > 0 or start_cost > 0
    if use_uc:
        rows += [
            row({GN: I, GH: I, CM: -I}),                       # output <= committed capacity
            row({CM: I}, [(K_GT, -1.0)]),                      # committed <= installed
            row({CM: minload * I, GN: -I, GH: -I}),            # output >= minload * committed
            row({CM: I - prv, SU: -I}),                        # started capacity >= increase in committed
        ]
    else:
        rows.append(row({GN: I, GH: I}, [(K_GT, -1.0)]))       # C7 as in v0.3
        ub[blk(CM):blk(CM) + T] = 0; ub[blk(SU):blk(SU) + T] = 0
    if beta < 1:
        rows.append(row({GH: (1 - beta) * I, GN: -beta * I}))  # C8 blend limit
    if not h2_turbine:
        ub[blk(GH):blk(GH) + T] = 0

    single = [caprow({K_BP: dur_min, K_BE: -1.0}),             # E_B >= dur_min * P_B
              caprow({K_BE: 1.0, K_BP: -dur_max})]             # E_B <= dur_max * P_B
    bsingle = [0.0, 0.0]
    lb = np.zeros(N)
    if reserve != "off" and not gt_firm:
        # the turbine cannot run at all in this case, so it gets no firm credit and its outage does not matter
        single.append(caprow({K_FC: -1.0, K_BP: -batt_credit})); bsingle.append(-L)
    elif reserve == "unit" and branch == "a":
        # at least one whole unit; lose one unit of unit_mw
        lb[K_GT] = unit_mw
        single.append(caprow({K_GT: -1.0, K_FC: -1.0, K_BP: -batt_credit})); bsingle.append(-(L + unit_mw))
    elif reserve == "unit" and branch == "b":
        # turbine no larger than one unit; lose the whole turbine
        ub[K_GT] = unit_mw
        single.append(caprow({K_FC: -1.0, K_BP: -batt_credit})); bsingle.append(-L)
    elif reserve == "count":
        single.append(caprow({K_GT: -(1.0 - 1.0 / n_units), K_FC: -1.0, K_BP: -batt_credit})); bsingle.append(-L)
    emis = sp.csr_matrix((np.full(T, CO2), (np.zeros(T, int), np.arange(blk(GN), blk(GN) + T))), shape=(1, N))

    Aub = sp.vstack(rows + single + [emis], format="csr")
    bub_fixed = np.concatenate([np.zeros(sum(r.shape[0] for r in rows)), bsingle])
    return dict(c=c, Aeq=Aeq, beq=beq, Aub=Aub, bub_fixed=bub_fixed, ub=ub, lb=lb, N=N, T=T, blk=blk, CO2=CO2,
                CFw=CFw, CFs=CFs, COMP=COMP, start_cost=start_cost, minload=minload, use_uc=use_uc,
                unit_mw=unit_mw, n_units=n_units, batt_credit=batt_credit, gt_firm=gt_firm)


def solve(m, cap_t, method="highs"):
    b = np.append(m["bub_fixed"], cap_t)
    t0 = time.time()
    r = linprog(m["c"], A_ub=m["Aub"], b_ub=b, A_eq=m["Aeq"], b_eq=m["beq"],
                bounds=list(zip(m.get("lb", np.zeros(m["N"])), m["ub"])), method=method)
    sec = round(time.time() - t0, 1)
    if r.status != 0:
        return dict(ok=False, sec=sec, message=r.message)
    x, T, blk = r.x, m["T"], m["blk"]
    m["x"] = x
    v = lambda k: x[blk(k):blk(k) + T]
    g = v(GN) + v(GH)
    avail = m["CFw"] * x[K_W] + m["CFs"] * x[K_PV]
    used = v(W) + v(S)
    bal = v(W) + v(S) + v(BD) + v(FC) + g - v(BC) - (1 + m["COMP"]) * v(EL) - L
    out = dict(
        ok=True, sec=sec, LCOE=round(r.fun / (L * T), 2),
        Wind_MW=round(x[K_W], 1), PV_MW=round(x[K_PV], 1),
        Batt_MW=round(x[K_BP], 1), Batt_MWh=round(x[K_BE], 1),
        Batt_hours=round(x[K_BE] / x[K_BP], 2) if x[K_BP] > 1e-6 else None,
        Elec_MW=round(x[K_EL], 1), H2_MWh=round(x[K_HS]), FC_MW=round(x[K_FC], 1), CCGT_MW=round(x[K_GT], 1),
        turbine_NG_MWh=round(v(GN).sum()), turbine_H2_MWh=round(v(GH).sum()), FC_MWh=round(v(FC).sum()),
        CO2_kt=round(v(GN).sum() * m["CO2"] / 1000, 1),
        curtailment=round(1 - used.sum() / avail.sum(), 3) if avail.sum() > 0 else 0.0,
        elec_CF=round(v(EL).sum() / (x[K_EL] * T), 3) if x[K_EL] > 1e-6 else 0.0,
        turbine_CF=round(g.sum() / (x[K_GT] * T), 3) if x[K_GT] > 1e-6 else 0.0,
        turbine_hours_on=int((g > 1e-4).sum()),
        # post-solve checks (Section 8 of the formulation)
        chk_simul_charge_discharge_h=int(((v(BC) > 1e-4) & (v(BD) > 1e-4)).sum()),
        chk_max_balance_residual_MW=float(f"{np.abs(bal).max():.2e}"),
    )
    # firm capacity left after the loss of the largest turbine unit, under each N+1 form (reported for every run)
    gt = x[K_GT] if m["gt_firm"] else 0.0
    other = x[K_FC] + m["batt_credit"] * x[K_BP]
    left_unit = gt - min(m["unit_mw"], gt) + other
    left_count = (1.0 - 1.0 / m["n_units"]) * gt + other
    out.update(firm_after_outage_unit_MW=round(left_unit, 1), n1_gap_unit_MW=round(max(0.0, L - left_unit), 1),
               firm_after_outage_count_MW=round(left_count, 1), n1_gap_count_MW=round(max(0.0, L - left_count), 1))
    if m["use_uc"]:
        su, cm = v(SU), v(CM)
        out.update(
            started_MW=round(su.sum()),
            equiv_full_starts=round(su.sum() / x[K_GT], 1) if x[K_GT] > 1e-6 else 0.0,
            start_cost_per_MWh=round(su.sum() * m["start_cost"] / (L * T), 3),
            hours_at_minload=int(((cm > 1e-4) & (g <= m["minload"] * cm + 1e-4)).sum()),
        )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--label", required=True)
    p.add_argument("--beta", type=float, default=1.0, help="H2 share of turbine fuel energy (blend limit)")
    p.add_argument("--premium", type=float, default=None,
                   help="CCGT capital premium for hydrogen capability; default 0.05, or 0 with --no-h2-turbine")
    p.add_argument("--cap", type=float, required=True, help="CO2 cap as a fraction of gas-only emissions")
    p.add_argument("--no-h2-turbine", action="store_true")
    p.add_argument("--dur-min", type=float, default=2.0)
    p.add_argument("--dur-max", type=float, default=10.0)
    p.add_argument("--minload", type=float, default=0.20)
    p.add_argument("--start-cost", type=float, default=None,
                   help="$/MW started, used as given; default is input G9 in the chosen dollars")
    p.add_argument("--dollars", choices=["2025", "source", "v04"], default="2025",
                   help="2025: all cost inputs in 2025$; source: source-year dollars (v0.3); "
                        "v04: source-year dollars except the start cost in 2025$ (v0.4)")
    p.add_argument("--source-year", action="append", default=[], metavar="ID=YEAR",
                   help="override the source dollar year of one cost input, e.g. C1=2022")
    p.add_argument("--reserve", choices=["off", "unit", "count"], default="off")
    p.add_argument("--branch", choices=["both", "a", "b"], default="both", help="only for --reserve unit")
    p.add_argument("--unit-mw", type=float, default=50.0)
    p.add_argument("--n-units", type=int, default=2)
    p.add_argument("--batt-credit", type=float, default=0.0)
    p.add_argument("--profiles", default="profiles_2014.csv")
    p.add_argument("--method", default="highs")
    p.add_argument("--out", default=None, help="append the result line to this .jsonl file")
    a = p.parse_args()
    if a.premium is None: a.premium = 0.0 if a.no_h2_turbine else 0.05
    sy = {k: int(y) for k, y in (item.split("=") for item in a.source_year)}
    C = model_costs(a.dollars, sy)
    start_cost = C["G9"] if a.start_cost is None else a.start_cost
    h2 = not a.no_h2_turbine
    gt_firm = not (a.cap == 0 and (not h2 or a.beta < 1))

    def run(branch):
        m = build(a.beta, a.premium, h2, a.dur_min, a.dur_max, a.minload, start_cost, a.profiles, C,
                  a.reserve, branch, a.unit_mw, a.n_units, a.batt_credit, gt_firm)
        return solve(m, a.cap * 876000 * m["CO2"], a.method)

    extra = {}
    if a.reserve == "unit" and gt_firm:
        branches = ["a", "b"] if a.branch == "both" else [a.branch]
        sols = {b: run(b) for b in branches}
        ok = {b: r for b, r in sols.items() if r["ok"]}
        best = min(ok, key=lambda b: ok[b]["LCOE"]) if ok else branches[0]
        r = sols[best]
        extra = dict(branch=best, **{f"LCOE_branch_{b}": (q["LCOE"] if q["ok"] else None) for b, q in sols.items()})
        r["sec"] = round(sum(q["sec"] for q in sols.values()), 1)
    else:
        r = run("a")
    res = dict(case=a.label, beta_energy=a.beta, premium=a.premium, cap_pct=round(a.cap * 100, 1),
               dollars=a.dollars, dur_min=a.dur_min, dur_max=a.dur_max, minload=a.minload,
               start_cost=round(start_cost, 2), reserve=a.reserve)
    if a.source_year: res["source_year_override"] = sy
    if a.reserve != "off":
        res.update(unit_mw=a.unit_mw, n_units=a.n_units, batt_credit=a.batt_credit, gt_firm=gt_firm, **extra)
    res.update(r)
    line = json.dumps(res)
    print(line)
    if a.out:
        with open(a.out, "a") as f: f.write(line + "\n")
