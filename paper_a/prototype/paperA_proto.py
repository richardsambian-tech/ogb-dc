"""Paper A prototype LP (v0.1) — Python / HiGHS via scipy.optimize.linprog.
One weather year (2014), hourly, islanded, cost minimization, zero unserved load.
Provisional inputs from PaperA_Input_Assumptions_v0.1.xlsx (base column).
Variable order: [Cw Cpv Eb Pel Eh Pfc Pg | w s bc bd soc el h fc g] (9 hourly blocks of T)."""
import numpy as np, pandas as pd, scipy.sparse as sp, time
from scipy.optimize import linprog

d = pd.read_csv("profiles_2014.csv"); CFs = d.SolarCF.values; CFw = d.WindCF.values
T = len(d); L = 100.0
i = 0.07
crf = lambda n: i*(1+i)**n/((1+i)**n-1)
# annualized $/MW-yr (or $/MWh-yr for energy capacities): (CAPEX*CRF + FOM)*1000
cap = np.array([
    (1600*crf(25)+43)*1000,    # Cw   wind, $/MW
    (900 *crf(30)+15)*1000,    # Cpv  PV, $/MW (provisional: post-credit value, see P1)
    (250 *crf(15)+5 )*1000,    # Eb   battery, $/MWh
    (1500*crf(20)+45)*1000,    # Pel  electrolyzer, $/MW
    (15  *crf(30)+0.18)*1000,  # Eh   H2 storage, $/MWh-H2
    (1500*crf(15)+45)*1000,    # Pfc  fuel cell, $/MW
    (1100*crf(30)+15)*1000])   # Pg   CCGT, $/MW
VAR_G = 6266/1000*4.5 + 3.4    # CCGT fuel + VOM, $/MWh  (= 31.6)
VAR_FC, VAR_EL = 10.0, 2.0
ec = ed = 0.96; eel, efc = 0.70, 0.55; C_RATE = 0.25
SOCMIN, SOCMAX, HMIN, HMAX = 0.20, 0.95, 0.10, 0.95

NC = 7; blk = lambda k: NC + k*T          # start index of hourly block k
W,S,BC,BD,SOC,EL,H,FC,G = range(9)
N = NC + 9*T
c = np.zeros(N); c[:NC] = cap
c[blk(G):blk(G)+T] = VAR_G; c[blk(FC):blk(FC)+T] = VAR_FC; c[blk(EL):blk(EL)+T] = VAR_EL

I = sp.identity(T, format="csr"); Z = lambda: sp.csr_matrix((T, N))
def row(blocks, capcol=None):
    """Build a T x N block: blocks = {hourly_block: matrix}, capcol = (cap_index, column_vector)."""
    M = sp.lil_matrix((T, N))
    parts = [sp.csr_matrix((T, NC))] + [blocks.get(k, sp.csr_matrix((T, T))) for k in range(9)]
    M = sp.hstack(parts, format="csr")
    if capcol is not None:
        j, v = capcol; M = M + sp.csr_matrix((v, (np.arange(T), np.full(T, j))), shape=(T, N))
    return M
shift = sp.csr_matrix((np.ones(T), (np.arange(T), (np.arange(T)+1) % T)), shape=(T, T))  # x_{t+1}, cyclic
ones = np.ones(T)

Aeq = sp.vstack([
    row({W:I, S:I, BD:I, FC:I, G:I, BC:-I, EL:-I}),                 # energy balance
    row({SOC: shift - I, BC: -ec*I, BD: (1/ed)*I}),                 # battery SOC, cyclic
    row({H: shift - I, EL: -eel*I, FC: (1/efc)*I})])                # H2 inventory, cyclic
beq = np.concatenate([np.full(T, L), np.zeros(T), np.zeros(T)])

Aub = sp.vstack([
    row({W:I}, (0, -CFw)), row({S:I}, (1, -CFs)),                   # renewable availability (curtailment allowed)
    row({BC:I}, (2, -C_RATE*ones)), row({BD:I}, (2, -C_RATE*ones)), # battery power = E/4
    row({SOC:I}, (2, -SOCMAX*ones)), row({SOC:-I}, (2, SOCMIN*ones)),
    row({EL:I}, (3, -ones)),
    row({H:I}, (4, -HMAX*ones)), row({H:-I}, (4, HMIN*ones)),
    row({FC:I}, (5, -ones)), row({G:I}, (6, -ones))])
bub = np.zeros(Aub.shape[0])

def solve(allowed):
    ub = np.full(N, np.inf)
    for j, name in enumerate(["wind","pv","batt","el","h2s","fc","gas"]):
        if name not in allowed: ub[j] = 0
    t0 = time.time()
    r = linprog(c, A_ub=Aub, b_ub=bub, A_eq=Aeq, b_eq=beq, bounds=list(zip(np.zeros(N), ub)), method="highs")
    x = r.x
    return dict(status=r.message, sec=round(time.time()-t0,1), cost=r.fun, lcoe=r.fun/(L*T),
                caps=dict(zip(["Wind_MW","PV_MW","Batt_MWh","Elec_MW","H2_MWh","FC_MW","CCGT_MW"], np.round(x[:NC],2))),
                gas_MWh=x[blk(G):blk(G)+T].sum(), fc_MWh=x[blk(FC):blk(FC)+T].sum())

if __name__ == "__main__":
    cases = {"A_gas_only":["gas"], "B_wind_pv_gas":["wind","pv","gas"],
             "C_renewable_H2_no_gas":["wind","pv","batt","el","h2s","fc"], "D_all":["wind","pv","batt","el","h2s","fc","gas"]}
    out = []
    for k, a in cases.items():
        s = solve(a); print(k, s["status"], s["sec"], "s | LCOE %.2f $/MWh" % s["lcoe"], s["caps"],
                            "gas %.0f MWh, FC %.0f MWh" % (s["gas_MWh"], s["fc_MWh"]))
        out.append({"case":k, "LCOE_USD_MWh":s["lcoe"], "annual_cost_USD":s["cost"], **s["caps"], "gas_MWh":s["gas_MWh"], "fc_MWh":s["fc_MWh"]})
    pd.DataFrame(out).to_csv("results_python.csv", index=False)
