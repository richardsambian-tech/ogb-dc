"""Build results_v05_summary.csv and results_v05_n1_summary.csv from the run files."""
import json, csv, sys
V04 = sys.argv[1] if len(sys.argv) > 1 else "runs_v04.jsonl"
load = lambda f: [json.loads(l) for l in open(f)]
old = {(d["case"], d["cap_pct"]): d for d in load(V04) if d["minload"] == 0.2}
new = {(d["case"], d["cap_pct"]): d for d in load("runs_v05.jsonl")}
caps, cases = (25.0, 10.0, 5.0, 0.0), ("noH2T", "b30", "b50", "b100")
cols = ["Wind_MW", "PV_MW", "Batt_MW", "Batt_MWh", "Batt_hours", "Elec_MW", "H2_MWh", "FC_MW", "CCGT_MW",
        "turbine_NG_MWh", "turbine_H2_MWh", "FC_MWh", "CO2_kt", "curtailment", "turbine_CF", "turbine_hours_on",
        "equiv_full_starts", "start_cost_per_MWh", "hours_at_minload"]
with open("results_v05_summary.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["co2_cap_pct_of_gas_only", "case", "LCOE_v04_source_year_dollars", "LCOE_v05_2025_dollars",
                "change_v05_minus_v04", "change_pct"] + cols +
               ["firm_MW_after_loss_of_50MW_unit", "shortfall_MW_fixed_unit_form",
                "firm_MW_after_loss_of_1_of_2_units", "shortfall_MW_unit_count_form"])
    for cap in caps:
        for c in cases:
            d, o = new[(c, cap)], old[(c, cap)]
            w.writerow([cap, c, o["LCOE"], d["LCOE"], round(d["LCOE"] - o["LCOE"], 2),
                        round(100 * (d["LCOE"] / o["LCOE"] - 1), 1)] + [d[k] + 0.0 if isinstance(d[k], float) else d[k] for k in cols] +
                       [d["firm_after_outage_unit_MW"], d["n1_gap_unit_MW"], d["firm_after_outage_count_MW"], d["n1_gap_count_MW"]])
n1 = load("n1_v05.jsonl")
order = {"unit": 0, "count": 1}
n1.sort(key=lambda d: (order[d["reserve"]], d["n_units"], cases.index(d["case"]), -d["cap_pct"]))
with open("results_v05_n1_summary.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["reserve_form", "n_units", "unit_MW", "co2_cap_pct_of_gas_only", "case", "LCOE_reserve_off", "LCOE_reserve_on",
                "added_cost", "added_pct", "turbine_counted_as_firm", "branch_kept", "LCOE_branch_a_turbine_at_least_one_unit",
                "LCOE_branch_b_turbine_at_most_one_unit", "CCGT_MW_off", "CCGT_MW_on", "FC_MW_off", "FC_MW_on",
                "Batt_MW_off", "Batt_MW_on", "Batt_hours_on", "Wind_MW_on", "PV_MW_on", "Elec_MW_on", "H2_MWh_on",
                "turbine_CF_on", "FC_MWh_on", "CO2_kt_on", "firm_MW_after_outage_on"])
    for d in n1:
        o = new[(d["case"], d["cap_pct"])]
        firm = d["firm_after_outage_unit_MW"] if d["reserve"] == "unit" else d["firm_after_outage_count_MW"]
        z = lambda x: x + 0.0 if isinstance(x, float) else x
        w.writerow(["fixed_unit" if d["reserve"] == "unit" else "unit_count",
                    "" if d["reserve"] == "unit" else d["n_units"], d["unit_mw"] if d["reserve"] == "unit" else "",
                    d["cap_pct"], d["case"], o["LCOE"], d["LCOE"], round(d["LCOE"] - o["LCOE"], 2),
                    round(100 * (d["LCOE"] / o["LCOE"] - 1), 1), d["gt_firm"], d.get("branch", ""),
                    d.get("LCOE_branch_a", ""), d.get("LCOE_branch_b", ""), z(o["CCGT_MW"]), z(d["CCGT_MW"]), z(o["FC_MW"]), z(d["FC_MW"]),
                    z(o["Batt_MW"]), z(d["Batt_MW"]), d["Batt_hours"], d["Wind_MW"], d["PV_MW"], z(d["Elec_MW"]), d["H2_MWh"],
                    d["turbine_CF"], d["FC_MWh"], d["CO2_kt"], firm])
print("ok", len(new), len(n1))
