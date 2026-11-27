"""Paper A prototype LP v0.3: adds a hydrogen-capable CCGT with an hourly blend limit (energy basis).
Turbine output g = gn (natural-gas share) + gh (hydrogen share); same efficiency on both fuels (input T4).
Hourly blend limit: gh <= beta*(gn + gh), beta = H2 share of fuel ENERGY.
H2 burned in the turbine = gh/eta_T (eta_T = CCGT LHV efficiency), drawn from the H2 store.
Fuel cost and CO2 apply to gn only; VOM applies to all turbine output.
Inputs: PaperA_Input_Assumptions_v0.2.xlsx base values (source-year dollars).
Usage: python paperA_proto_v03.py <label> <beta_energy> <premium> <co2_cap_fraction>
       label 'noH2T' disables hydrogen firing in the turbine (regression test against v0.2)."""
import numpy as np, pandas as pd, scipy.sparse as sp, time, json, sys
from scipy.optimize import linprog
d=pd.read_csv("profiles_2014.csv"); CFs,CFw=d.SolarCF.values,d.WindCF.values
T,L,i=len(d),100.0,0.07
crf=lambda n:i*(1+i)**n/((1+i)**n-1)
def build(beta,premium,h2_turbine=True):
    P=[(1626,25,43),(1379,30,22.9),(334,15,13),(2000,20,45),(15,30,0.18),(1500,20,7.03),(1100*(1+premium),30,15)]
    cap=np.array([(c*crf(n)+f)*1000 for c,n,f in P])
    HR=6226; FUEL=HR/1000*4.5; VOM=3.4; CO2=53.06*HR/1e6
    etaT=3412/(HR/1.108)
    VFC=0.63*1500*1000/25000+1.27; VEL=0.11*2000*1000/40000
    eb=np.sqrt(0.85); eel,efc=0.60,0.48; COMP=2.2/33.33*eel
    NC=7; W,S,BC,BD,SOC,EL,H,FC,GN,GH=range(10); NB=10; N=NC+NB*T; blk=lambda k:NC+k*T
    c=np.zeros(N); c[:NC]=cap
    for k,v in [(GN,FUEL+VOM),(GH,VOM),(FC,VFC),(EL,VEL)]: c[blk(k):blk(k)+T]=v
    I=sp.identity(T,format="csr"); o=np.ones(T)
    def row(b,capcol=None):
        M=sp.hstack([sp.csr_matrix((T,NC))]+[b.get(k,sp.csr_matrix((T,T))) for k in range(NB)],format="csr")
        if capcol: j,v=capcol; M=M+sp.csr_matrix((v,(np.arange(T),np.full(T,j))),shape=(T,N))
        return M
    Sh=sp.csr_matrix((o,(np.arange(T),(np.arange(T)+1)%T)),shape=(T,T))
    Aeq=sp.vstack([row({W:I,S:I,BD:I,FC:I,GN:I,GH:I,BC:-I,EL:-(1+COMP)*I}),
                   row({SOC:Sh-I,BC:-eb*I,BD:(1/eb)*I}),
                   row({H:Sh-I,EL:-eel*I,FC:(1/efc)*I,GH:(1/etaT)*I})])
    beq=np.concatenate([np.full(T,L),np.zeros(2*T)])
    rows=[row({W:I},(0,-CFw)),row({S:I},(1,-CFs)),row({BC:I},(2,-.25*o)),row({BD:I},(2,-.25*o)),
          row({SOC:I},(2,-.95*o)),row({SOC:-I},(2,.20*o)),row({EL:I},(3,-o)),row({H:I},(4,-.95*o)),row({H:-I},(4,.10*o)),
          row({FC:I},(5,-o)),row({GN:I,GH:I},(6,-o))]
    if beta<1: rows.append(row({GH:(1-beta)*I,GN:-beta*I}))
    Aub=sp.vstack(rows)
    emis=sp.csr_matrix((np.full(T,CO2),(np.zeros(T,int),np.arange(blk(GN),blk(GN)+T))),shape=(1,N))
    ub=np.full(N,np.inf)
    if not h2_turbine: ub[blk(GH):blk(GH)+T]=0
    return dict(c=c,Aeq=Aeq,beq=beq,Aub=Aub,emis=emis,ub=ub,N=N,blk=blk,ids=(GN,GH,FC,EL),CO2=CO2)
def solve(m,cap_t):
    A=sp.vstack([m["Aub"],m["emis"]]); b=np.append(np.zeros(m["Aub"].shape[0]),cap_t)
    t0=time.time(); r=linprog(m["c"],A_ub=A,b_ub=b,A_eq=m["Aeq"],b_eq=m["beq"],bounds=list(zip(np.zeros(m["N"]),m["ub"])),method="highs")
    x=r.x; GN,GH,FC,EL=m["ids"]; s=lambda k:x[m["blk"](k):m["blk"](k)+T].sum()
    return dict(ok=r.status==0,sec=round(time.time()-t0,1),LCOE=round(r.fun/(L*T),2),
        Wind_MW=round(x[0],1),PV_MW=round(x[1],1),Batt_MWh=round(x[2],1),Elec_MW=round(x[3],1),H2_MWh=round(x[4]),FC_MW=round(x[5],1),CCGT_MW=round(x[6],1),
        turbine_NG_MWh=round(s(GN)),turbine_H2_MWh=round(s(GH)),FC_MWh=round(s(FC)),CO2_kt=round(s(GN)*m["CO2"]/1000,1))
if __name__=="__main__":
    label,beta,prem,capf=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]),float(sys.argv[4])
    m=build(beta,prem,h2_turbine=(label!="noH2T"))
    print(json.dumps({"case":label,"beta_energy":beta,"premium":prem,"cap_pct":int(capf*100),**solve(m,capf*876000*m["CO2"])}))
