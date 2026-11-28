# Paper A prototype LP (v0.1): Python vs MATLAB cross-check

Same linear program, written independently in two languages.

- `paperA_proto.py`: Python, HiGHS solver via `scipy.optimize.linprog(method="highs")`
- `paperA_proto_matlab.m`: MATLAB, `linprog` (default algorithm and interior-point)
- `profiles_2014.csv`: hourly solar and wind capacity factors, 2014 (ERA5, from the v3 database)
- `results_python.csv`: Python results, for comparison

## Model (v0.1)
One weather year, 8,760 hours, islanded, 100 MW constant load, zero unserved load.
Minimizes annualized cost: capacity costs (CAPEX x CRF + fixed O&M) plus hourly variable costs.
Cyclic end-of-year battery SOC and H2 inventory. Curtailment allowed.
Inputs: provisional base values from PaperA_Input_Assumptions_v0.1.xlsx.
Not yet included: CCGT minimum load (needs integer variables), compression energy,
hydrogen-capable turbines, grid cases, ten weather years.

## How to run the MATLAB version
1. Put `paperA_proto_matlab.m` and `profiles_2014.csv` in one folder.
2. Run `results = paperA_proto_matlab;`
3. Compare `results_matlab.csv` with `results_python.csv`.

## What "the same" means
- Annual cost and LCOE should agree to within about 0.01% for every case.
- Capacities can differ slightly in case C if several designs have the same optimal cost.
  Compare cost first; differences in cost mean a modeling difference.

## v0.3 (hydrogen-capable CCGT)
`paperA_proto_v03.py <label> <beta_energy> <premium> <co2_cap_fraction>`
Example: `python paperA_proto_v03.py b100 1.0 0.05 0.0`
Results: `runs_v03.jsonl` (full detail per run) and `results_v03_summary.csv`.
Blend limits by volume -> energy share: 30% -> 0.1145, 50% -> 0.2318, 100% -> 1.0.
The no-H2-turbine and 30% results were produced with the identical script in an earlier session;
the noH2T regression at the 10% cap reproduced v0.2 exactly (97.63).

## v0.4 (battery power/energy split, CCGT minimum load, N+1 switch)
`paperA_proto_v04.py <label> <beta> <premium> <co2_cap_frac> [minload=0.2] [startcost=55] [reserve=0] [--regress]`
- Battery: power $372/kW and energy $241/kWh (Cole et al. 2025); duration 2-10 h; fixed O&M on energy.
- CCGT: linear relaxation of unit commitment, 20% minimum load of committed capacity, start cost
  $55 per MW started (NREL 2012 warm start, 2011$, not yet escalated).
- N+1 reserve (off by default): P_GT/2 + P_FC + P_B >= L (two equal turbine units).
- `--regress` sets min load 0, start cost 0 and a 4-h battery; reproduces v0.3 (97.63 at the 10% cap).
Results: runs_v04.jsonl and results_v04_summary.csv.
