# Verification log

Rule: nothing is tagged or merged to `main` until the lead developer has reproduced it from a fresh clone
using only committed lockfiles and `data/frozen`. Claude drafts code and tests; this log records the human check.

| Date (UTC) | Git SHA | Dataset version | Machine / OS | Scope | `make verify-data` | `make compare` | Verified by | Notes |
|---|---|---|---|---|---|---|---|---|
| 2026-10-11 | c336b86 | none (placeholder costs) | Windows 11, Julia 1.13.1, Python 3.13.16 | Stage 2: unit tests (7 passed) + REopt smoke test L1-TXA-A1 | n/a (no frozen data yet) | n/a (smoke test compared to hand calc: all within 1e-4) | RKS | REopt 1.0.0 + HiGHS 1.26.0 pinned in julia/Manifest.toml. Unserved energy exactly at allowance (43.8 MWh); see D13, D18. |
## 2026-11-27: Paper A prototype LP, v0.1 to v0.3
- v0.1 cross-check: same LP in Python (HiGHS) and MATLAB (dual-simplex-highs and
  interior-point). All four cases matched; LCOE 43.43 / 43.43 / 128.16 / 43.43 USD/MWh.
- v0.2: inputs from PaperA_Input_Assumptions_v0.2. Gas-only = 43.25 USD/MWh,
  matching the hand check. 0% CO2 cap equals the no-gas case (154.53).
- v0.3: H2-capable CCGT. With H2 firing disabled, reproduces v0.2 at the
  10% cap (97.63). Results in paper_a/prototype/results_v03_summary.csv.
- Not yet verified: MATLAB cross-check of v0.3; wind CF net vs gross (input R3).

## 2026-11-27: Paper A v0.4 (commit 49bcc80)
- Regression: with min load 0, start cost 0 and a 4-h battery, v0.4 reproduces v0.3
  at the 10% CO2 cap (97.63 USD/MWh, identical capacities).
- Post-solve check: zero hours with simultaneous battery charge and discharge in all
  six v0.4 runs (reviewer R2-15).
- Not yet verified: MATLAB cross-check of v0.3/v0.4; wind CF net vs gross (input R3).

## 2026-11-27: Paper A v0.4 replaced (supersedes the 49bcc80 entry above)
- v0.4 is now the Project version: start cost escalated to 2025$ (77.49 USD/MW),
  battery fixed O&M split between energy and power, N+1 with battery credit 0.
- Regression: 91.01 (H2 turbine) and 97.63 (no H2 turbine) at the 10% cap, equal to v0.3.
- 35 runs (24 sweep, 2 regression, 9 integer test): no simultaneous battery charge and
  discharge; max balance residual 1.2e-9 MW.
- Integer test: whole-unit commitment adds 0.7-2.9% to LCOE in 3 cases.
