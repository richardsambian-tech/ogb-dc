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

Not yet updated to v0.4: the MATLAB cross-check. The N+1 reserve was not run in v0.4; it is run in v0.5 (below).

## v0.5 (all costs in 2025 dollars; N+1 reserve run)
`paperA_proto_v05.py`, decision PA-D15 and the N+1 runs for PA-D13 in `PaperA_Input_Assumptions_v0.5.xlsx` (28 Nov 2026; the workbook is in `paper_a/inputs/` in the repository).

Base case: `python paperA_proto_v05.py --label b100 --beta 1.0 --cap 0.10 --out runs_v05.jsonl`

| Change | Default | Switch back |
|---|---|---|
| Every cost input is converted from its source dollar year to 2025$ with the BEA GDP implicit price deflator | `--dollars 2025` | `--dollars v04` (v0.4), `--dollars source` (v0.3) |
| N+1 reserve, fixed unit size: CCGT + fuel cell + credit x battery power >= load + min(unit, CCGT). Solved as two linear programs (turbine at least one unit; turbine at most one unit), the cheaper is kept | `--reserve off` | `--reserve unit --unit-mw 50` |
| N+1 reserve, fixed number of equal units: (1 - 1/N) x CCGT + fuel cell + credit x battery power >= load | `--reserve off` | `--reserve count --n-units 2` |

In both reserve forms the battery credit is 0 (`--batt-credit`), wind and solar get no credit, and the turbine gets no
credit when it cannot run at all (0% cap without 100% hydrogen firing). The reserve is a capacity rule only: it does not
check that enough hydrogen is stored to ride through a long outage, and it does not consider the loss of a fuel-cell unit.
`--source-year ID=YEAR` changes the source dollar year of one input (for example `--source-year C1=2022`).

### Dollar years
Factors to 2025$: 2011 x 1.409, 2022 x 1.092, 2023 x 1.053, 2024 x 1.026.

| Input | Source value | Source year | 2025$ |
|---|---|---|---|
| Wind CAPEX / fixed O&M | 1,626 / 43 | 2024 / 2023 | 1,668.80 / 45.26 |
| Solar CAPEX / fixed O&M | 1,379 / 22.9 | 2024 | 1,415.30 / 23.50 |
| Battery energy / power / fixed O&M | 241 / 372 / 13 | 2024 | 247.34 / 381.79 / 13.34 |
| Electrolyzer CAPEX / fixed O&M | 2,000 / 45 | 2022 | 2,184.15 / 49.14 |
| Fuel-cell fixed / variable O&M | 7.03 / 1.27 | 2022 | 7.68 / 1.39 |
| CCGT CAPEX / fixed / variable O&M | 1,100 / 15 / 3.4 | 2023 | 1,157.87 / 15.79 / 3.58 |
| CCGT start cost | 55 | 2011 | 77.49 |
| Gas price | 4.5 | 2025 | 4.50 |
| Fuel-cell CAPEX; hydrogen storage CAPEX / fixed O&M | 1,500; 15 / 0.18 | none entered | used as entered |

Wind fixed O&M was listed as 2024$ in v0.4; it is corrected to 2023$ because the 2025 ATB reports in 2023$.
Open: the dollar years of the fuel-cell CAPEX (C1) and of hydrogen storage (S1, S2). The source figure for the fuel cell
is 1,352 $/kW in 2022$, which is 1,476 in 2025$, so 1,500 is treated as a rounded 2025$ value.

### Regression
`regression_v05.jsonl`: the v0.5 script with `--dollars source --dur-min 4 --dur-max 4 --minload 0 --start-cost 0` gives
91.01 (100% H2 turbine, 10% cap) and 97.63 (no H2 turbine, 10% cap), equal to v0.3. With `--dollars v04` it gives 92.71
(100% H2 turbine, 10% cap) and 153.33 (no H2 turbine, 0% cap), equal to v0.4 in every reported field.

### Results, reserve off (LCOE, $/MWh)
`runs_v05.jsonl` (16 runs) and `results_v05_summary.csv`.

| CO2 cap | No H2 turbine | 30% blend | 50% blend | 100% H2 |
|---|---|---|---|---|
| 25% | 67.21 | 67.74 | 67.74 | 67.74 |
| 10% | 101.19 | 100.31 | 99.33 | 96.14 |
| 5% | 120.88 | 120.29 | 119.34 | 111.56 |
| 0% | 158.11 | 158.11 | 158.11 | 141.98 |

Against v0.4 the LCOE rises by 2.0 to 5.2 $/MWh (3.1 to 3.8%). Capacities change little and the ranking of the options
does not change.

### Results, N+1 reserve (added LCOE, $/MWh)
`n1_v05.jsonl` (18 runs) and `results_v05_n1_summary.csv`. Battery credit 0.

| CO2 cap | Case | Reserve off | Fixed 50 MW unit | 2 equal units | 3 equal units |
|---|---|---|---|---|---|
| 25% | No H2 turbine | 67.21 | +6.25 | +8.54 | |
| 10% | No H2 turbine | 101.19 | +7.19 | +6.26 | +4.39 |
| 5% | No H2 turbine | 120.88 | +7.37 | +4.46 | |
| 0% | No H2 turbine | 158.11 | +2.38 | (same as fixed unit) | |
| 25% | 100% H2 turbine | 67.74 | +6.52 | +8.54 | |
| 10% | 100% H2 turbine | 96.14 | +6.85 | +8.51 | +5.95 |
| 5% | 100% H2 turbine | 111.56 | +7.02 | +8.59 | |
| 0% | 100% H2 turbine | 141.98 | +7.26 | +8.68 | +6.24 |

Fixed 50 MW unit: with the 100% H2 turbine the plant grows from about 92-99 MW to 150 MW (3 x 50 MW) and no fuel cell is
built. Without the H2 turbine the model adds both turbine and fuel-cell capacity (10% cap: turbine 70.5 -> 119.8 MW, fuel
cell 19.3 -> 30.2 MW); at the 0% cap the fuel cell grows from 84.2 to 100 MW. The turbine capacity is not forced to a
whole number of 50 MW units.
Equal units: the model keeps the turbine at or below 100 MW and adds 37 to 76 MW of fuel cell. With the 100% H2 turbine
this fuel cell runs very little (at most 3,200 MWh a year). The unit size is then set by the model (for example
2 x 33.5 MW with no H2 turbine at the 10% cap), not fixed at 50 MW.

### Sensitivities
`sens_v05.jsonl`.
- Fuel-cell CAPEX treated as 2022$ (1,638 $/kW in 2025$), no H2 turbine: 101.55 at the 10% cap (+0.36) and 159.63 at the 0% cap (+1.52).
- Battery credit 1 instead of 0, fixed 50 MW unit, 10% cap: the reserve adds 1.75 (100% H2 turbine) and 0.63 (no H2 turbine)
  instead of 6.85 and 7.19. The model meets the rule with 56 to 62 MW of 2 to 4 hour battery, which would not cover a long outage.
  (The 100% H2 turbine run solved only the branch with the turbine at least one unit.)

All 42 solves (16 + 18 + 4 + 4 regression) passed the post-solve checks (no hour with battery charging and discharging
together; balance residual at most 6.7e-10 MW).

### Sources for the dollar years
- Deflator: BEA GDP implicit price deflator (FRED A191RD3A086NBEA), https://fred.stlouisfed.org/data/A191RD3A086NBEA.txt
- ATB 2025 dollar year (2023$): https://atb.nlr.gov/electricity/2025/definitions
- AEO2025 Table 3 (2024$): https://www.eia.gov/outlooks/aeo/assumptions/pdf/EMM_Assumptions.pdf
- Cole et al. 2025 (2024$): https://docs.nlr.gov/docs/fy25osti/93281.pdf
- DOE Hydrogen Program Record 24005 (2022$): https://www.hydrogen.energy.gov/docs/hydrogenprogramlibraries/pdfs/24005-clean-hydrogen-production-cost-pem-electrolyzer.pdf
- EIA / Sargent & Lundy capital cost study (2023$): https://www.eia.gov/analysis/studies/powerplants/capitalcost/pdf/capital_cost_AEO2025.pdf
- Reznicek et al. 2026 (2022$): https://www.osti.gov/servlets/purl/3018256

Not yet updated to v0.5: the formulation document (waiting for the choice of N+1 form), the integer test, and the MATLAB cross-check.
