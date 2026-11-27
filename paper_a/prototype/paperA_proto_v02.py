"""Paper A prototype LP v0.2 — inputs from PaperA_Input_Assumptions_v0.2.xlsx (source-year $, deflators not yet applied).
Adds: compression electricity, per-MWh stack replacement, emissions-cap sweep.
Variables: [Cw Cpv Eb Pel Eh Pfc Pg | w s bc bd soc el h fc g]"""
import numpy as np, pandas as pd, scipy.sparse as sp, time, json
from scipy.optimize import linprog
d = pd.read_csv("profiles_2014.csv"); CFs, CFw = d.SolarCF.values, d.WindCF.values
T, L, i = len(d), 100.0, 0.07
crf = lambda n: i*(1+i)**n/((1+i)**n-1)
P = dict(  # v0.2 base values
 wind=(1626,25,43), pv=(1379,30,22.9), batt=(334,15,13), el=(2000,20,45), h2s=(15,30,0.18), fc=(1500,20,7.03), gas=(1100,30,15))
cap = np.array([(c*crf(n)+f)*1000 for (c,n,f) in P.values()])
HR, GASP, VOM_G, CO2F = 6226, 4.5, 3.4, 53.06
VAR_G = HR/1000*GASP + VOM_G                    # 31.42 $/MWh
CO2_G = CO2F*HR/1000/1000                       # t/MWh = 0.330
VAR_FC = 0.63*1500*1000/25000 + 1.27            # 39.07 $/MWh
VAR_EL = 0.11*2000*1000/40000                   # 5.5 $/MWh of input
eb = np.sqrt(0.85); eel, efc = 0.60, 0.48
COMP = 2.2/33.33*eel                            # MWh compression per MWh electrolyzer input
NC=7; W,S,BC,BD,SOC,EL,H,FC,G = range(9); N=NC+9*T; blk=lambda k: NC+k*T
c=np.zeros(N); c[:NC]=cap; c[blk(G):blk(G)+T]=VAR_G; c[blk(FC):blk(FC)+T]=VAR_FC; c[blk(EL):blk(EL)+T]=VAR_EL
I=sp.identity(T,format="csr"); o=np.ones(T)
def row(b, capcol=None):
    M=sp.hstack([sp.csr_matrix((T,NC))]+[b.get(k,sp.csr_matrix((T,T))) for k in range(9)],format="csr")
    if capcol: j,v=capcol; M=M+sp.csr_matrix((v,(np.arange(T),np.full(T,j))),shape=(T,N))
    return M
Sh=sp.csr_matrix((o,(np.arange(T),(np.arange(T)+1)%T)),shape=(T,T))
Aeq=sp.vstack([row({W:I,S:I,BD:I,FC:I,G:I,BC:-I,EL:-(1+COMP)*I}),
               row({SOC:Sh-I,BC:-eb*I,BD:(1/eb)*I}), row({H:Sh-I,EL:-eel*I,FC:(1/efc)*I})])
beq=np.concatenate([np.full(T,L),np.zeros(2*T)])
Aub=sp.vstack([row({W:I},(0,-CFw)),row({S:I},(1,-CFs)),row({BC:I},(2,-.25*o)),row({BD:I},(2,-.25*o)),
    row({SOC:I},(2,-.95*o)),row({SOC:-I},(2,.20*o)),row({EL:I},(3,-o)),row({H:I},(4,-.95*o)),row({H:-I},(4,.10*o)),
    row({FC:I},(5,-o)),row({G:I},(6,-o))])
emis=sp.csr_matrix((np.full(T,CO2_G),(np.zeros(T,int),np.arange(blk(G),blk(G)+T))),shape=(1,N))
names=["wind","pv","batt","el","h2s","fc","gas"]
def solve(allowed, cap_t=None):
    ub=np.array([np.inf if n in allowed else 0 for n in names]+[np.inf]*(9*T))
    A,b=(sp.vstack([Aub,emis]),np.append(np.zeros(Aub.shape[0]),cap_t)) if cap_t is not None else (Aub,np.zeros(Aub.shape[0]))
    t0=time.time(); r=linprog(c,A_ub=A,b_ub=b,A_eq=Aeq,b_eq=beq,bounds=list(zip(np.zeros(N),ub)),method="highs"); x=r.x
    gas=x[blk(G):blk(G)+T].sum(); avail=(x[0]*CFw+x[1]*CFs).sum(); used=x[blk(W):blk(W)+T].sum()+x[blk(S):blk(S)+T].sum()
    soc=x[blk(SOC):blk(SOC)+T]; h=x[blk(H):blk(H)+T]
    return dict(ok=r.status==0, sec=round(time.time()-t0,1), LCOE=round(r.fun/(L*T),2),
        Wind_MW=round(x[0],1),PV_MW=round(x[1],1),Batt_MWh=round(x[2],1),Elec_MW=round(x[3],1),H2_MWh=round(x[4],0),FC_MW=round(x[5],1),CCGT_MW=round(x[6],1),
        gas_share=round(gas/(L*T),3), CO2_kt=round(gas*CO2_G/1000,1), curtail=round(1-used/avail,3) if avail>1 else 0,
        fc_MWh=round(x[blk(FC):blk(FC)+T].sum(),0), el_CF=round(x[blk(EL):blk(EL)+T].sum()/(x[3]*T),3) if x[3]>0.1 else 0)
if __name__=="__main__":
    import sys
    base=876000*CO2_G
    which=sys.argv[1]
    if which=="A": res={"A_gas_only":solve(["gas"])}
    elif which=="C": res={"C_renewable_H2_no_gas":solve(names[:6])}
    else:
        f=float(which); res={f"D_cap_{int(f*100)}pct":solve(names, f*base)}
    for k,v in res.items(): print(json.dumps({"case":k,**v}))
