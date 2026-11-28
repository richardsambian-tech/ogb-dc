"""Paper A prototype LP v0.4.

Changes from v0.3 (each can be switched back to the v0.3 behaviour for regression tests):

1. Battery power and energy are separate capacity variables with separate costs
   (Cole et al. 2025: 241 $/kWh energy + 372 $/kW power, 2024$; 4 h gives 334 $/kWh, input B1).
   Fixed O&M is split in the same proportion (it is defined as a share of CAPEX).
   Duration E_B/P_B is free between --dur-min and --dur-max hours (default 2 to 10).
   v0.3 behaviour: --dur-min 4 --dur-max 4.

2. CCGT minimum load with start-up cost, as a linear relaxation of unit commitment.
   Committed capacity c(t) <= P_GT; turbine output between minload*c(t) and c(t);
   started capacity u(t) >= c(t) - c(t-1), charged at the start cost per MW started.
   Base: minload 0.20, start cost 55 $/MW-start (NREL/Intertek APTECH 2012, warm start, 2011$)
   escalated to 2025$ with the BEA GDP implicit price deflator (128.893 / 91.481).
   v0.3 behaviour: --minload 0 --start-cost 0.

3. N+1 firm-capacity reserve, OFF by default (--reserve off).
   --reserve n1 adds: P_GT + P_FC + credit*P_B >= L + unit size (unit size 50 MW, 2 x 50 MW plant).
   The battery credit defaults to 0 and is provisional.

Everything else is identical to v0.3 (same inputs, same hydrogen-capable CCGT with hourly blend limit).

Usage:
  python paperA_proto_v04.py --label b100 --beta 1.0 --cap 0.10
  python paperA_proto_v04.py --label noH2T --no-h2-turbine --cap 0.10 --dur-min 4 --dur-max 4 --minload 0 --start-cost 0
"""
import argparse, json, time
import numpy as np, pandas as pd, scipy.sparse as sp
from scipy.optimize import linprog

GDP_DEFLATOR_2011, GDP_DEFLATOR_2025 = 91.481, 128.893   # BEA NIPA Table 1.1.9 (2017 = 100), via FRED A191RD3A086NBEA
START_COST_2011 = 55.0                                   # $/MW capacity per warm start, combined cycle, 2011$
START_COST_BASE = START_COST_2011 * GDP_DEFLATOR_2025 / GDP_DEFLATOR_2011
BATT_E_CAPEX, BATT_P_CAPEX, BATT_FOM_4H = 241.0, 372.0, 13.0   # $/kWh, $/kW, $/kWh-yr at 4 h
UNIT_MW = 50.0                                           # CCGT unit size (2 x 50 MW)

L, RATE = 100.0, 0.07
crf = lambda n: RATE * (1 + RATE) ** n / ((1 + RATE) ** n - 1)

# hourly variable blocks
W, S, BC, BD, SOC, EL, H, FC, GN, GH, CM, SU = range(12)
NB = 12
# capacity variables
K_W, K_PV, K_BE, K_EL, K_HS, K_FC, K_GT, K_BP = range(8)
NC = 8


def build(beta, premium, h2_turbine, dur_min, dur_max, minload, start_cost, reserve, batt_credit, profiles):
    d = pd.read_csv(profiles)
    CFs, CFw = d.SolarCF.values, d.WindCF.values
    T = len(d)

    # annualized capacity costs, $/MW-yr or $/MWh-yr
    fom_e = BATT_FOM_4H * BATT_E_CAPEX / 334.0          # $/kWh-yr
    fom_p = BATT_FOM_4H * BATT_P_CAPEX / 334.0          # $/kW-yr
    cap = np.zeros(NC)
    cap[K_W] = (1626 * crf(25) + 43) * 1000
    cap[K_PV] = (1379 * crf(30) + 22.9) * 1000
    cap[K_BE] = (BATT_E_CAPEX * crf(15) + fom_e) * 1000
    cap[K_BP] = (BATT_P_CAPEX * crf(15) + fom_p) * 1000
    cap[K_EL] = (2000 * crf(20) + 45) * 1000
    cap[K_HS] = (15 * crf(30) + 0.18) * 1000
    cap[K_FC] = (1500 * crf(20) + 7.03) * 1000
    cap[K_GT] = (1100 * (1 + premium) * crf(30) + 15) * 1000

    HR = 6226; FUEL = HR / 1000 * 4.5; VOM = 3.4; CO2 = 53.06 * HR / 1e6
    etaT = 3412 / (HR / 1.108)
    VFC = 0.63 * 1500 * 1000 / 25000 + 1.27; VEL = 0.11 * 2000 * 1000 / 40000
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
    if reserve == "n1":
        single.append(caprow({K_GT: -1.0, K_FC: -1.0, K_BP: -batt_credit})); bsingle.append(-(L + UNIT_MW))
    emis = sp.csr_matrix((np.full(T, CO2), (np.zeros(T, int), np.arange(blk(GN), blk(GN) + T))), shape=(1, N))

    Aub = sp.vstack(rows + single + [emis], format="csr")
    bub_fixed = np.concatenate([np.zeros(sum(r.shape[0] for r in rows)), bsingle])
    return dict(c=c, Aeq=Aeq, beq=beq, Aub=Aub, bub_fixed=bub_fixed, ub=ub, N=N, T=T, blk=blk, CO2=CO2,
                CFw=CFw, CFs=CFs, COMP=COMP, start_cost=start_cost, minload=minload, use_uc=use_uc)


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
    p.add_argument("--start-cost", type=float, default=START_COST_BASE, help="$/MW started (2025$)")
    p.add_argument("--reserve", choices=["off", "n1"], default="off")
    p.add_argument("--batt-credit", type=float, default=0.0)
    p.add_argument("--profiles", default="profiles_2014.csv")
    p.add_argument("--method", default="highs")
    p.add_argument("--out", default=None, help="append the result line to this .jsonl file")
    a = p.parse_args()
    if a.premium is None: a.premium = 0.0 if a.no_h2_turbine else 0.05
    m = build(a.beta, a.premium, not a.no_h2_turbine, a.dur_min, a.dur_max, a.minload, a.start_cost,
              a.reserve, a.batt_credit, a.profiles)
    res = dict(case=a.label, beta_energy=a.beta, premium=a.premium, cap_pct=round(a.cap * 100, 1),
               dur_min=a.dur_min, dur_max=a.dur_max, minload=a.minload, start_cost=round(a.start_cost, 2),
               reserve=a.reserve, **solve(m, a.cap * 876000 * m["CO2"], a.method))
    line = json.dumps(res)
    print(line)
    if a.out:
        with open(a.out, "a") as f: f.write(line + "\n")
