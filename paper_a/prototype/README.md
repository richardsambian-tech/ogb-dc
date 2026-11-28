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

## v0.4 (battery duration, CCGT minimum load and starts, N+1 switch)
`paperA_proto_v04.py`, decisions of 27 Nov 2026 (PA-D11, PA-D13, PA-D14 in `PaperA_Input_Assumptions_v0.4.xlsx`).

Base case: `python paperA_proto_v04.py --label b100 --beta 1.0 --cap 0.10 --out runs_v04.jsonl`
No hydrogen turbine: add `--no-h2-turbine` (the 5% turbine premium is then set to 0, as in v0.3).

| Change | Default | Switch back to v0.3 |
|---|---|---|
| Battery power (MW) and energy (MWh) are separate variables: 241 $/kWh + 372 $/kW (4 h = 334 $/kWh); duration free between 2 and 10 h | `--dur-min 2 --dur-max 10` | `--dur-min 4 --dur-max 4` |
| CCGT minimum load as a share of committed capacity, with a cost per MW started (linear relaxation of unit commitment) | `--minload 0.20`, `--start-cost 77.49` (55 $/MW, 2011$, in 2025$) | `--minload 0 --start-cost 0` |
| N+1 firm-capacity reserve: CCGT + fuel cell + credit x battery power >= load + 50 MW | `--reserve off` | (off) |

The N+1 switch (`--reserve n1`, `--batt-credit`) is written but not yet run or tested. Start fuel is not included.

### Regression (v0.3 switches)
`regression_v04.jsonl`: 100% H2 turbine at the 10% cap gives 91.01 $/MWh and no H2 turbine gives 97.63 $/MWh,
both equal to v0.3.

### Results
`runs_v04.jsonl`: 16 full v0.4 runs, plus 8 runs with `--minload 0 --start-cost 0` (battery change only).
`results_v04_summary.csv`: v0.3 against v0.4 by CO2 cap and turbine option, with the change split into the
battery part and the minimum-load-and-start part, plus capacities, battery hours, starts, and hours at minimum load.
Every run passed the post-solve checks (no hour with battery charging and discharging together; balance residual at most 1.2e-9 MW).

### Integer test (PA-D11)
`python paperA_v04_integer_test.py --label b100 --beta 1.0 --cap 0.10 --out integer_test_v04.jsonl`
Plant fixed at 2 x 50 MW. The relaxed LP gives a lower bound; two rounded whole-unit schedules, each re-optimized,
give upper bounds. The whole-unit optimum lies between them.

| Case | Lower bound | Best upper bound | Gap |
|---|---|---|---|
| 100% H2 turbine, 10% cap | 93.02 | 94.29 | 1.4% |
| 100% H2 turbine, 0% cap | 137.36 | 138.28 | 0.7% |
| No H2 turbine, 25% cap | 65.23 | 67.10 | 2.9% |

The upper bounds come from simple rounding rules, not a full integer solve, so the true gap may be smaller.

### Sources for the new inputs (to be page-checked; status OPEN in the workbook)
- Battery cost split: Cole et al. 2025, Cost Projections for Utility-Scale Battery Storage: 2025 Update, https://docs.nlr.gov/docs/fy25osti/93281.pdf
- Start cost: Kumar et al. 2012, Power Plant Cycling Costs (NREL/Intertek APTECH), https://docs.nrel.gov/docs/fy12osti/55433.pdf
- Minimum load: Agora Energiewende 2017, Flexibility in thermal power plants, https://www.agora-energiewende.de/fileadmin/Projekte/2017/Flexibility_in_thermal_plants/115_flexibility-report-WEB.pdf ; EPA 2024 efficient-generation TSD, https://www.epa.gov/system/files/documents/2024-04/tsd-efficient-generation-combustion-turbine-egus-april-2024.pdf
- Deflator: BEA GDP implicit price deflator (FRED A191RD3A086NBEA), https://fred.stlouisfed.org/data/A191RD3A086NBEA.txt

`Paper-A-Model-Formulation-v0.4.docx`: formulation document for this version (battery power variable and duration
limits in C3, commitment, minimum load and starts in C7, reserve switch in C10, start cost in the objective,
integer-test table in Section 8). `Paper-A-Model-Formulation-v0.3.docx` is kept for reference.

Not yet updated to v0.4: the MATLAB cross-check. The N+1 reserve switch has not been run.
