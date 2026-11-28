"""Paper A prototype LP v0.4.
New in v0.4 (decisions in the Model Formulation doc, Section 9):
  1. Battery power P_B (MW) and energy E_B (MWh) are separate variables with separate costs
     ($372/kW power, $241/kWh energy, Cole et al. 2025); duration limited to 2-10 h.
     Fixed O&M ($13/kWh-yr) stays on energy.
  2. CCGT minimum stable load (base 20% of committed capacity) via a linear relaxation of
     unit commitment: committed capacity u(t), start-ups su(t) >= u(t) - u(t-1), start cost
     $55 per MW started (NREL 2012 warm-start median, 2011$ -- NOT yet escalated).
  3. N+1 reserve switch (off by default): with 2 equal turbine units the largest unit is P_GT/2,
     so  P_GT/2 + P_FC + P_B >= L.
Regression mode (--regress): min load 0, start cost 0, duration fixed at 4 h, must reproduce v0.3.
Variables: [Cw Cpv PB EB Pel Eh Pfc Pg | w s bc bd soc el h fc gn gh u su]
Usage: python paperA_proto_v04.py <label> <beta> <premium> <co2_cap_frac> [minload] [startcost] [reserve 0/1] [--regress]"""
import numpy as np, pandas as pd, scipy.sparse as sp, time, json, sys
from scipy.optimize import linprog
d=pd.read_csv("profiles_2014.csv"); CFs,CFw=d.SolarCF.values,d.WindCF.values
T,L,i=len(d),100.0,0.07
crf=lambda n:i*(1+i)**n/((1+i)**n-1)
def build(beta,premium,minload=0.2,startcost=55.0,reserve=False,regress=False,h2_turbine=True):
    cap=np.array([(1626*crf(25)+43)*1000,(1379*crf(30)+22.9)*1000,
                  372*crf(15)*1000,(241*crf(15)+13)*1000,
                  (2000*crf(20)+45)*1000,(15*crf(30)+0.18)*1000,(1500*crf(20)+7.03)*1000,
                  (1100*(1+premium)*crf(30)+15)*1000])
    HR=6226; FUEL=HR/1000*4.5; VOM=3.4; CO2=53.06*HR/1e6; etaT=3412/(HR/1.108)
    VFC=0.63*1500*1000/25000+1.27; VEL=0.11*2000*1000/40000
    eb=np.sqrt(0.85); eel,efc=0.60,0.48; COMP=2.2/33.33*eel
    if regress: minload,startcost=0.0,0.0
    NC=8; CW,CPV,PB,EB,PEL,EH,PFC,PG=range(8)
    W,S,BC,BD,SOC,EL,H,FC,GN,GH,U,SU=range(12); NB=12; N=NC+NB*T; blk=lambda k:NC+k*T
    c=np.zeros(N); c[:NC]=cap
    for k,v in [(GN,FUEL+VOM),(GH,VOM),(FC,VFC),(EL,VEL),(SU,startcost)]: c[blk(k):blk(k)+T]=v
    I=sp.identity(T,format="csr"); o=np.ones(T); Z=sp.csr_matrix((T,T))
    def row(b,capcol=None):
        M=sp.hstack([sp.csr_matrix((T,NC))]+[b.get(k,Z) for k in range(NB)],format="csr")
        if capcol: j,v=capcol; M=M+sp.csr_matrix((v,(np.arange(T),np.full(T,j))),shape=(T,N))
        return M
    def caprow(coefs):  # single row over capacity columns
        r=np.zeros(N); 
        for j,v in coefs.items(): r[j]=v
        return sp.csr_matrix(r)
    Sh=sp.csr_matrix((o,(np.arange(T),(np.arange(T)+1)%T)),shape=(T,T))      # x(t+1)
    Pr=sp.csr_matrix((o,(np.arange(T),(np.arange(T)-1)%T)),shape=(T,T))      # x(t-1)
    eq=[row({W:I,S:I,BD:I,FC:I,GN:I,GH:I,BC:-I,EL:-(1+COMP)*I}),
        row({SOC:Sh-I,BC:-eb*I,BD:(1/eb)*I}),
        row({H:Sh-I,EL:-eel*I,FC:(1/efc)*I,GH:(1/etaT)*I})]
    beq=[np.full(T,L),np.zeros(T),np.zeros(T)]
    ub_rows=[row({W:I},(CW,-CFw)),row({S:I},(CPV,-CFs)),
        row({BC:I},(PB,-o)),row({BD:I},(PB,-o)),
        row({SOC:I},(EB,-.95*o)),row({SOC:-I},(EB,.20*o)),
        row({EL:I},(PEL,-o)),row({H:I},(EH,-.95*o)),row({H:-I},(EH,.10*o)),
        row({FC:I},(PFC,-o)),
        row({GN:I,GH:I,U:-I}),                 # output <= committed capacity
        row({U:I},(PG,-o)),                    # committed <= installed
        row({U:minload*I,GN:-I,GH:-I}),        # output >= minload * committed
        row({U:I-Pr,SU:-I})]                   # su(t) >= u(t) - u(t-1), cyclic
    bub=[np.zeros(r.shape[0]) for r in ub_rows]
    if beta<1: ub_rows.append(row({GH:(1-beta)*I,GN:-beta*I})); bub.append(np.zeros(T))
    if regress:   # battery duration fixed at 4 h: P_B = E_B/4
        eq.append(caprow({PB:1,EB:-0.25})); beq.append(np.zeros(1))
    else:         # duration 2-10 h: E_B/10 <= P_B <= E_B/2
        ub_rows+= [caprow({PB:1,EB:-0.5}),caprow({PB:-1,EB:0.1})]; bub+=[np.zeros(1),np.zeros(1)]
    if reserve:   # N+1 with two equal turbine units: P_GT/2 + P_FC + P_B >= L
        ub_rows.append(caprow({PG:-0.5,PFC:-1,PB:-1})); bub.append(np.array([-L]))
    emis=sp.csr_matrix((np.full(T,CO2),(np.zeros(T,int),np.arange(blk(GN),blk(GN)+T))),shape=(1,N))
    ub=np.full(N,np.inf)
    if not h2_turbine: ub[blk(GH):blk(GH)+T]=0
    return dict(c=c,Aeq=sp.vstack(eq),beq=np.concatenate(beq),Aub=sp.vstack(ub_rows+[emis]),
                bub=np.concatenate(bub),N=N,blk=blk,CO2=CO2,ids=dict(GN=GN,GH=GH,FC=FC,EL=EL,BC=BC,BD=BD,U=U,SU=SU,SOC=SOC,H=H))
def solve(m,cap_t):
    b=m["bub"].copy(); b=np.append(b,cap_t)
    t0=time.time(); r=linprog(m["c"],A_ub=m["Aub"],b_ub=b,A_eq=m["Aeq"],b_eq=m["beq"],bounds=list(zip(np.zeros(m["N"]),np.full(m["N"],np.inf) if "ub" not in m else m["ub"])),method="highs")
    x=r.x; ids=m["ids"]; v=lambda k:x[m["blk"](ids[k]):m["blk"](ids[k])+T]
    both=int(np.sum((v("BC")>1e-6)&(v("BD")>1e-6)))
    return dict(ok=r.status==0,sec=round(time.time()-t0,1),LCOE=round(r.fun/(L*T),2),
        Wind_MW=round(x[0],1),PV_MW=round(x[1],1),Batt_MW=round(x[2],1),Batt_MWh=round(x[3],1),
        Batt_hours=round(x[3]/x[2],2) if x[2]>0.1 else None,
        Elec_MW=round(x[4],1),H2_MWh=round(x[5]),FC_MW=round(x[6],1),CCGT_MW=round(x[7],1),
        turbine_NG_MWh=round(v("GN").sum()),turbine_H2_MWh=round(v("GH").sum()),FC_MWh=round(v("FC").sum()),
        MW_started=round(v("SU").sum()),CO2_kt=round(v("GN").sum()*m["CO2"]/1000,1),hours_charge_and_discharge=both)
if __name__=="__main__":
    a=[x for x in sys.argv[1:] if not x.startswith("--")]; regress="--regress" in sys.argv
    label,beta,prem,capf=a[0],float(a[1]),float(a[2]),float(a[3])
    minload=float(a[4]) if len(a)>4 else 0.2; startc=float(a[5]) if len(a)>5 else 55.0; res=bool(int(a[6])) if len(a)>6 else False
    m=build(beta,prem,minload,startc,res,regress,h2_turbine=(label!="noH2T"))
    if label=="noH2T": m["ub"]=np.full(m["N"],np.inf); m["ub"][m["blk"](m["ids"]["GH"]):m["blk"](m["ids"]["GH"])+T]=0
    out={"case":label,"beta":beta,"premium":prem,"cap_pct":int(round(capf*100)),"minload":0 if regress else minload,
         "startcost":0 if regress else startc,"reserve":res,"regress":regress,**solve(m,capf*876000*m["CO2"])}
    print(json.dumps(out))
