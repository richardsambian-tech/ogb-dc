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

## 2026-11-28: Paper A v0.4 replaced (commit 93285a9; supersedes the 49bcc80 entry above)
- v0.4 is now the Project version: start cost escalated to 2025$ (77.49 USD/MW),
  battery fixed O&M split between energy and power, N+1 with battery credit 0.
- Regression: 91.01 (H2 turbine) and 97.63 (no H2 turbine) at the 10% cap, equal to v0.3.
- 35 runs (24 sweep, 2 regression, 9 integer test): no simultaneous battery charge and
  discharge; max balance residual 1.2e-9 MW.
- Integer test: whole-unit commitment adds 0.7-2.9% to LCOE in 3 cases.

## 2026-11-28: Paper A v0.4 fresh-clone regression (commit 93285a9)
- Run by the Perplexity assistant, not by the lead developer. Fresh clone of `main` at
  93285a9 with no local changes. Linux x86_64, Python 3.14.8, SciPy 1.18.1 (HiGHS), NumPy 2.5.5.
- Commands, run from `paper_a/prototype` (without `--out`, so no committed file changes):
  - `python paperA_proto_v04.py --label reg_b100 --beta 1.0 --cap 0.10 --dur-min 4 --dur-max 4 --minload 0 --start-cost 0`
  - `python paperA_proto_v04.py --label reg_noH2T --no-h2-turbine --cap 0.10 --dur-min 4 --dur-max 4 --minload 0 --start-cost 0`
  - `python paperA_proto_v04.py --label b100 --beta 1.0 --cap 0.10`
- Results: 91.01 and 97.63 USD/MWh (v0.3 settings, equal to v0.3) and 92.71 USD/MWh
  (v0.4 base case, 100% H2 turbine, 10% cap). Every reported field (capacities, energy,
  CO2, post-solve checks) equals the committed lines in `regression_v04.jsonl` and
  `runs_v04.jsonl`; only the solve time differs.
- Not rerun: the other 23 sweep runs and the 9 integer-test runs.
- Limits of this check: the prototype has no lockfile and SciPy is not pinned in
  `pyproject.toml`; Python 3.14 is outside `requires-python` (<3.14).
- Lead-developer reproduction (RKS): 2026-11-28, Windows, fresh clone of `main` at 93285a9.
  `reg_b100` gave 91.01 and `reg_noH2T` gave 97.63 USD/MWh; every reported field equals
  `regression_v04.jsonl`, only the solve time differs. The v0.4 base case (92.71) was not
  rerun by RKS. Python and SciPy versions were not recorded.
- Commit ee29c8e held a reformatted copy of this file (escaped underscores, placeholder
  versions, and a 92.71 value RKS had not rerun). This text replaces it.
- Not yet verified: N+1 reserve switch (never run); MATLAB cross-check of v0.3/v0.4;
  wind CF net vs gross (input R3).
