import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [validationPath, ablationPath, summaryPath, sensitivityPath, confirmationPath, outputPath] = process.argv.slice(2);
if (!outputPath) throw new Error("usage: node build_results_workbook.mjs validation.json ablation.json summary.json sensitivity.json confirmation.json output.xlsx");

const validation = JSON.parse(await fs.readFile(validationPath, "utf8"));
const ablation = JSON.parse(await fs.readFile(ablationPath, "utf8"));
const summary = JSON.parse(await fs.readFile(summaryPath, "utf8"));
const sensitivity = JSON.parse(await fs.readFile(sensitivityPath, "utf8"));
const confirmation = JSON.parse(await fs.readFile(confirmationPath, "utf8"));
const wb = Workbook.create();

const colors = { navy: "#17365D", blue: "#D9EAF7", pale: "#F3F6F9", orange: "#FCE4D6", green: "#E2F0D9", line: "#B8C2CC" };

function title(sheet, text, cols = 8) {
  sheet.showGridLines = false;
  const r = sheet.getRangeByIndexes(0, 0, 1, cols);
  r.merge(); r.values = [[text]];
  r.format = { fill: colors.navy, font: { name: "Arial", bold: true, color: "#FFFFFF", size: 14 }, rowHeight: 28, verticalAlignment: "center" };
}

function header(range) {
  range.format = { fill: colors.blue, font: { name: "Arial", bold: true, color: "#17365D", size: 10 }, borders: { preset: "outside", style: "thin", color: colors.line }, verticalAlignment: "center", wrapText: true };
}

function body(range) {
  range.format = { font: { name: "Arial", size: 10 }, borders: { preset: "inside", style: "thin", color: "#D9E0E6" }, verticalAlignment: "center" };
}

function fit(sheet, range = null) {
  const used = range || sheet.getUsedRange();
  used.format.autofitColumns(); used.format.autofitRows();
}

// Protocol
{
  const s = wb.worksheets.add("Protocol"); title(s, "Experiment Protocol", 6);
  const rows = [["Field", "Value"],
    ["Protocol", validation.protocol.name],
    ["Truck count", validation.protocol.truck_count],
    ["Shift (min)", validation.protocol.shift_min],
    ["Scenario version", validation.protocol.scenario.scenario_version],
    ["Seeds", validation.protocol.seeds.join(", ")],
    ["Policies", validation.protocol.policies.join(", ")],
    ["Loading-time variation", validation.protocol.scenario.loading_time_variation_pct],
    ["Hard constraints", validation.protocol.scenario.hard_constraints],
    ["Shift-end return required", validation.protocol.scenario.require_shift_end_return],
    ["Ablation seeds", ablation.seeds.join(", ")],
    ["Tuned fixed window (min)", summary.matched_control?.selected_window_min ?? "N/A"],
    ["Post-hoc nominal comparator (min)", 0.464],
    ["Statistical interval", "Paired Student t 95% CI"],
    ["Frozen confirmation seeds", confirmation.protocol.seeds.join(", ")],
    ["Frozen contrasts", confirmation.protocol.contrast_family.join(", ")],
    ["Multiplicity control", "Holm, familywise alpha 0.05"],
    ["Independent serialized-log replay", confirmation.independent_audit.all_runs_passed]];
  s.getRange(`A3:B${rows.length+2}`).values = rows; header(s.getRange("A3:B3")); body(s.getRange(`A4:B${rows.length+2}`));
  s.getRange("B10").format.numberFormat = "0.0%"; s.freezePanes.freezeRows(3); fit(s);
  s.getRange("A:A").format.columnWidth = 29; s.getRange("B:B").format.columnWidth = 70;
}

// Screening
{
  const s = wb.worksheets.add("Screening"); title(s, "Fixed-window Screening on Five Development Seeds", 8);
  const heads=["Nominal window (min)","Runs","Safe","Mean throughput (t)","Facility queue (min)","Dispatch hold (min)","Realized window (min)","Selected"];
  s.getRange("A3:H3").values=[heads]; header(s.getRange("A3:H3"));
  const selected=summary.matched_control?.selected_window_min;
  const rows=Object.entries(summary.matched_control?.screening_summaries ?? {}).map(([name,v])=>{
    const nominal=Number(name.replace("fixed_",""));
    return [nominal,v.run_count,v.safe,v.total_tons_mean,v.truck_queue_min_mean,v.dispatch_hold_min_mean,v.mean_batch_window_min_mean,Math.abs(nominal-selected)<1e-12];
  });
  s.getRange(`A4:H${rows.length+3}`).values=rows; body(s.getRange(`A4:H${rows.length+3}`));
  s.getRange(`A4:A${rows.length+3}`).format.numberFormat="0.000"; s.getRange(`D4:G${rows.length+3}`).format.numberFormat="#,##0.000";
  s.freezePanes.freezeRows(3); fit(s);
}

// Run-level data
{
  const s = wb.worksheets.add("Run-level Data"); title(s, "Paired Holdout Run-level KPIs", 14);
  const cols = ["Policy","Seed","Throughput (t)","Trips","Facility queue (min)","Load queue (min)","Swap queue (min)","Dispatch hold (min)","Minimum SOC (%)","P50 decision (ms)","P95 decision (ms)","GPS distance (%)","Inferred distance (%)","Fallback distance (%)"];
  const rows = validation.runs.map(r => { const k=r.kpi; const p=k.route_source_distance_pct; return [r.policy,r.seed,k.total_tons,k.completed_trips,k.truck_queue_min,k.load_queue_min,k.swap_queue_min,k.dispatch_hold_min,k.minimum_soc_pct,k.decision_time_p50_ms,k.decision_time_p95_ms,p.gps_calibrated,p.inferred,p.formula_fallback]; });
  s.getRange("A3:N3").values=[cols]; s.getRange(`A4:N${rows.length+3}`).values=rows; header(s.getRange("A3:N3")); body(s.getRange(`A4:N${rows.length+3}`));
  s.getRange(`C4:H${rows.length+3}`).format.numberFormat = "#,##0.00"; s.getRange(`I4:N${rows.length+3}`).format.numberFormat = "0.000";
  s.tables.add(`A3:N${rows.length+3}`, true, "HoldoutRuns"); s.freezePanes.freezeRows(3); fit(s);
}

// Paired deltas
{
  const s = wb.worksheets.add("Paired Deltas"); title(s, "Paired Differences and 95% Confidence Intervals", 7);
  const rows = [["Comparison","Metric","Mean","CI low","CI high","Std. dev.","n"]];
  for (const [comp, metrics] of Object.entries(validation.paired_deltas)) {
    for (const [metric, v] of Object.entries(metrics)) rows.push([comp,metric,v.mean,v.ci95_low,v.ci95_high,v.std_dev,v.n]);
  }
  s.getRange(`A3:G${rows.length+2}`).values=rows; header(s.getRange("A3:G3")); body(s.getRange(`A4:G${rows.length+2}`));
  s.getRange(`C4:F${rows.length+2}`).format.numberFormat = "#,##0.000"; s.freezePanes.freezeRows(3); fit(s);
}

// Main Results
{
  const s = wb.worksheets.add("Main Results"); title(s, "Main Policy Comparison", 11);
  const heads=["Policy","Throughput (t)","Trips","Facility queue (truck-min)","Load queue (truck-min)","Swap queue (truck-min)","Dispatch hold (truck-min)","Minimum SOC (%)","P50 (ms)","P95 (ms)","Throughput vs Rolling"];
  s.getRange("A3:K3").values=[heads]; header(s.getRange("A3:K3"));
  const order=["rolling","layer11_refined","layer12_adaptive"];
  const rows=order.map((p,i)=>{const v=summary.main_results[p]; return [p,v.total_tons,v.completed_trips,v.truck_queue_min,v.load_queue_min,v.swap_queue_min,v.dispatch_hold_min,v.minimum_soc_pct,v.decision_time_p50_ms,v.decision_time_p95_ms,null];});
  s.getRange("A4:J6").values=rows.map(r=>r.slice(0,10));
  s.getRange("K4").formulas=[["=0"]]; s.getRange("K5").formulas=[["=(B5-$B$4)/$B$4"]]; s.getRange("K6").formulas=[["=(B6-$B$4)/$B$4"]];
  body(s.getRange("A4:K6")); s.getRange("B4:J6").format.numberFormat="#,##0.00"; s.getRange("K4:K6").format.numberFormat="0.00%";
  s.getRange("A8:D8").values=[["Key paired comparison","Mean","CI low","CI high"]]; header(s.getRange("A8:D8"));
  const d=validation.paired_deltas.layer12_adaptive_vs_layer11_refined;
  const cw=summary.derived.layer12_vs_layer11_combined_wait_min;
  const pr=[["Throughput (t)",d.total_tons.mean,d.total_tons.ci95_low,d.total_tons.ci95_high],["Dispatch hold (truck-min)",d.dispatch_hold_min.mean,d.dispatch_hold_min.ci95_low,d.dispatch_hold_min.ci95_high],["Facility queue (truck-min)",d.truck_queue_min.mean,d.truck_queue_min.ci95_low,d.truck_queue_min.ci95_high],["Facility queue + hold (truck-min)",cw.mean,cw.ci95_low,cw.ci95_high]];
  s.getRange("A9:D12").values=pr; body(s.getRange("A9:D12")); s.getRange("B9:D12").format.numberFormat="#,##0.00"; fit(s);
  if (summary.matched_control) {
    const selected=summary.matched_control.selected_window_min;
    const tuned=summary.matched_control.paired_comparisons.layer12_vs_tuned_fixed.metrics.total_tons;
    const matched=summary.matched_control.paired_comparisons.layer12_vs_matched_0p464_fixed.metrics.total_tons;
    s.getRange("A14:D14").values=[["Matched fixed-window controls","Mean","CI low","CI high"]]; header(s.getRange("A14:D14"));
    s.getRange("A15:D16").values=[
      [`Layer12 minus selected ${selected.toFixed(3)}-min fixed (t)`,tuned.mean,tuned.ci95_low,tuned.ci95_high],
      ["Layer12 minus 0.464-min fixed (t)",matched.mean,matched.ci95_low,matched.ci95_high]
    ];
    body(s.getRange("A15:D16")); s.getRange("B15:D16").format.numberFormat="#,##0.00"; fit(s);
  }
  if (summary.zero_wait_control) {
    const z=summary.zero_wait_control.paired_vs_adaptive.metrics.total_tons;
    const zs=summary.zero_wait_control.holdout_summary;
    s.getRange("A18:D18").values=[["Shared-backend zero-wait control","Mean","CI low","CI high"]]; header(s.getRange("A18:D18"));
    s.getRange("A19:D20").values=[
      ["Zero-wait MCF throughput (t)",zs.total_tons_mean,null,null],
      ["Layer12 minus zero-wait MCF (t)",z.mean,z.ci95_low,z.ci95_high]
    ]; body(s.getRange("A19:D20")); s.getRange("B19:D20").format.numberFormat="#,##0.00"; fit(s);
  }
}

// Ablation
{
  const s = wb.worksheets.add("Ablation"); title(s, "Twenty-seed Component Ablation", 12);
  const heads=["Variant","Runs","Safe","Throughput mean","Facility queue mean","Dispatch hold mean","Tons Δ","Tons CI low","Tons CI high","Hold Δ","Hold CI low","Hold CI high"];
  s.getRange("A3:L3").values=[heads]; header(s.getRange("A3:L3"));
  const rows=[];
  for (const [name,v] of Object.entries(ablation.summaries)) {
    const td=v.paired_vs_full?.total_tons; const hd=v.paired_vs_full?.dispatch_hold_min;
    rows.push([name,v.run_count,v.safe,v.total_tons_mean,v.truck_queue_min_mean,v.dispatch_hold_min_mean,td?.mean??0,td?.ci95_low??0,td?.ci95_high??0,hd?.mean??0,hd?.ci95_low??0,hd?.ci95_high??0]);
  }
  s.getRange(`A4:L${rows.length+3}`).values=rows; body(s.getRange(`A4:L${rows.length+3}`)); s.getRange(`D4:L${rows.length+3}`).format.numberFormat="#,##0.00"; fit(s);
}

// Provenance
{
  const s = wb.worksheets.add("Provenance"); title(s, "Data-source Provenance", 7);
  s.getRange("A3:D3").values=[["Policy","GPS speed + task-SOC (%)","Inferred (%)","Formula fallback (%)"]]; header(s.getRange("A3:D3"));
  const rows=Object.entries(summary.main_results).map(([p,v])=>[p,v.provenance_pct.gps_calibrated,v.provenance_pct.inferred,v.provenance_pct.formula_fallback]);
  s.getRange("A4:D6").values=rows; body(s.getRange("A4:D6")); s.getRange("B4:D6").format.numberFormat="0.000";
  s.getRange("A9:B9").values=[["Network support category","Segments"]]; header(s.getRange("A9:B9"));
  s.getRange("A10:B12").values=Object.entries(summary.network_support); body(s.getRange("A10:B12")); fit(s);
  s.getRange("A14:B14").values=[["Solver provenance","Value"]]; header(s.getRange("A14:B14"));
  const proof=validation.solver_backend_proof;
  s.getRange("A15:B20").values=[
    ["Required backend",proof.required_backend],
    ["OR-Tools version",proof.ortools_version],
    ["Primary calls",proof.backend_method_call_counts.ortools_min_cost_flow],
    ["Fallback calls",proof.fallback_backend_calls_total],
    ["Validation JSON schema",validation._schema_version],
    ["Configuration hash",validation.runs.find(r=>r.policy==="layer12_adaptive").dispatch_config_hash]
  ]; body(s.getRange("A15:B20")); fit(s);
}

// Paper-ready tables
{
  const s = wb.worksheets.add("Paper Tables"); title(s, "Paper-ready Result Tables", 9);
  s.getRange("A3:I3").values=[["Policy","Throughput (t)","Trips","Facility queue (truck-min)","Load queue (truck-min)","Swap queue (truck-min)","Dispatch hold (truck-min)","Min SOC (%)","Safe runs"]]; header(s.getRange("A3:I3"));
  const order=["rolling","layer11_refined","layer12_adaptive"];
  const rows=order.map(p=>{const v=summary.main_results[p]; return [p,v.total_tons,v.completed_trips,v.truck_queue_min,v.load_queue_min,v.swap_queue_min,v.dispatch_hold_min,v.minimum_soc_pct,"20/20"];});
  s.getRange("A4:I6").values=rows; body(s.getRange("A4:I6")); s.getRange("B4:H6").format.numberFormat="#,##0.00";
  s.getRange("A8:E8").values=[["Layer12 vs Fixed-window","Mean","95% CI low","95% CI high","Interpretation"]]; header(s.getRange("A8:E8"));
  const d=validation.paired_deltas.layer12_adaptive_vs_layer11_refined;
  const cw=summary.derived.layer12_vs_layer11_combined_wait_min;
  s.getRange("A9:E12").values=[
    ["Throughput (t)",d.total_tons.mean,d.total_tons.ci95_low,d.total_tons.ci95_high,"Positive values favor Layer12"],
    ["Dispatch hold (truck-min)",d.dispatch_hold_min.mean,d.dispatch_hold_min.ci95_low,d.dispatch_hold_min.ci95_high,"Negative values favor Layer12"],
    ["Facility queue (truck-min)",d.truck_queue_min.mean,d.truck_queue_min.ci95_low,d.truck_queue_min.ci95_high,"Reports physical waiting"],
    ["Facility queue + hold (truck-min)",cw.mean,cw.ci95_low,cw.ci95_high,"Negative values favor Layer12"]];
  body(s.getRange("A9:E12")); s.getRange("B9:D12").format.numberFormat="#,##0.00"; fit(s);
  if (summary.matched_control) {
    const selected=summary.matched_control.selected_window_min;
    const tuned=summary.matched_control.paired_comparisons.layer12_vs_tuned_fixed.metrics.total_tons;
    const matched=summary.matched_control.paired_comparisons.layer12_vs_matched_0p464_fixed.metrics.total_tons;
    s.getRange("A14:E14").values=[["Matched fixed-window control","Mean","95% CI low","95% CI high","Interpretation"]]; header(s.getRange("A14:E14"));
    s.getRange("A15:E16").values=[
      [`Layer12 minus selected ${selected.toFixed(3)}-min fixed (t)`,tuned.mean,tuned.ci95_low,tuned.ci95_high,"Negative values favor fixed timing"],
      ["Layer12 minus matched 0.464-min fixed (t)",matched.mean,matched.ci95_low,matched.ci95_high,"Negative values favor fixed timing"]
    ];
    body(s.getRange("A15:E16")); s.getRange("B15:D16").format.numberFormat="#,##0.00";
    const hs=summary.matched_control.holdout_summaries;
    s.getRange("A18:I18").values=[["Fixed control","Throughput (t)","Trips","Facility queue (truck-min)","Load queue (truck-min)","Swap queue (truck-min)","Dispatch hold (truck-min)","Min SOC (%)","Safe runs"]]; header(s.getRange("A18:I18"));
    const fixedRows=[
      [`Selected ${selected.toFixed(3)}-min fixed`,hs.tuned_fixed.total_tons_mean,hs.tuned_fixed.completed_trips_mean,hs.tuned_fixed.truck_queue_min_mean,hs.tuned_fixed.load_queue_min_mean,hs.tuned_fixed.swap_queue_min_mean,hs.tuned_fixed.dispatch_hold_min_mean,hs.tuned_fixed.minimum_soc_pct_mean,"20/20"],
      ["Post-hoc nominal 0.464-min fixed",hs.matched_0p464_fixed.total_tons_mean,hs.matched_0p464_fixed.completed_trips_mean,hs.matched_0p464_fixed.truck_queue_min_mean,hs.matched_0p464_fixed.load_queue_min_mean,hs.matched_0p464_fixed.swap_queue_min_mean,hs.matched_0p464_fixed.dispatch_hold_min_mean,hs.matched_0p464_fixed.minimum_soc_pct_mean,"20/20"]
    ];
    if (summary.zero_wait_control) {
      const z=summary.zero_wait_control.holdout_summary;
      fixedRows.push(["Zero-wait MCF",z.total_tons_mean,z.completed_trips_mean,z.truck_queue_min_mean,z.load_queue_min_mean,z.swap_queue_min_mean,z.dispatch_hold_min_mean,z.minimum_soc_pct_mean,"20/20"]);
    }
    const fixedEnd=18+fixedRows.length;
    s.getRange(`A19:I${fixedEnd}`).values=fixedRows; body(s.getRange(`A19:I${fixedEnd}`)); s.getRange(`B19:H${fixedEnd}`).format.numberFormat="#,##0.00";
  }
  fit(s);
}

// Optimization headroom and illustrative model depth
{
  const s = wb.worksheets.add("Headroom"); title(s, "Layer12 Optimization Headroom and Model-depth Audit", 8);
  s.getRange("A3:E3").values=[["Diagnostic","Value","Unit","Interpretation","Evidence status"]]; header(s.getRange("A3:E3"));
  const h=summary.optimization_headroom;
  s.getRange("A4:E10").values=[
    ["Adaptive wins vs selected fixed",h.adaptive_wins,"seeds","Out of 20 paired holdout seeds","Exploratory"],
    ["Selected fixed wins",h.selected_wins,"seeds","Out of 20 paired holdout seeds","Exploratory"],
    ["Best-of-two mean",h.best_of_two_mean_tons,"t/shift","Noncausal seed-level envelope","Diagnostic upper bound"],
    ["Envelope gain vs selected fixed",h.best_of_two_gain_vs_selected_tons,"t/shift","Maximum selector headroom","Diagnostic upper bound"],
    ["Envelope gain vs adaptive",h.best_of_two_gain_vs_adaptive_tons,"t/shift","Adaptive mean regret","Diagnostic upper bound"],
    ["Selected fixed mean regret",h.selected_mean_regret_tons,"t/shift","Relative to best-of-two envelope","Diagnostic upper bound"],
    ["Adaptive maximum regret",h.adaptive_max_regret_tons,"t/shift","Worst paired seed","Diagnostic upper bound"]
  ]; body(s.getRange("A4:E10")); s.getRange("B4:B10").format.numberFormat="#,##0.00";
  if (summary.zero_wait_control) {
    const z=summary.zero_wait_control.paired_vs_adaptive.metrics;
    s.getRange("A11:E12").values=[
      ["Zero-wait MCF mean throughput",summary.zero_wait_control.holdout_summary.total_tons_mean,"t/shift","Immediate centralized assignment","Exploratory"],
      ["Adaptive minus zero-wait MCF",z.total_tons.mean,"t/shift",`95% CI [${z.total_tons.ci95_low.toFixed(2)}, ${z.total_tons.ci95_high.toFixed(2)}]`,"Exploratory paired contrast"]
    ]; body(s.getRange("A11:E12")); s.getRange("B11:B12").format.numberFormat="#,##0.00";
  }
  s.getRange("A13:C13").values=[["Illustrative model-depth input","Value","Formula / meaning"]]; header(s.getRange("A13:C13"));
  s.getRange("A14:C17").values=[
    ["Feature count",12,"Causal clearing features"],
    ["Logistic parameters",null,"d + 1"],
    ["Hidden layer 1",32,"Illustrative MLP width"],
    ["Hidden layer 2",16,"Illustrative MLP width"]
  ];
  s.getRange("B15").formulas=[["=B14+1"]];
  s.getRange("A18:C18").values=[["MLP parameters",null,"(d+1)h1 + (h1+1)h2 + (h2+1)"]];
  s.getRange("B18").formulas=[["=(B14+1)*B16+(B16+1)*B17+(B17+1)"]];
  body(s.getRange("A14:C18")); s.getRange("B14:B18").format.numberFormat="#,##0";
  s.getRange("A21:G21").values=[["Nominal horizon (min)","Runs","Mean throughput (t)","Facility queue (truck-min)","Dispatch hold (truck-min)","Realized window (min)","Selected"]]; header(s.getRange("A21:G21"));
  const selected=summary.matched_control.selected_window_min;
  const gridRows=Object.entries(summary.matched_control.screening_summaries).map(([name,v])=>{
    const nominal=Number(name.replace("fixed_",""));
    return [nominal,v.run_count,v.total_tons_mean,v.truck_queue_min_mean,v.dispatch_hold_min_mean,v.mean_batch_window_min_mean,Math.abs(nominal-selected)<1e-12];
  });
  s.getRange(`A22:G${gridRows.length+21}`).values=gridRows; body(s.getRange(`A22:G${gridRows.length+21}`));
  s.getRange(`A22:A${gridRows.length+21}`).format.numberFormat="0.000"; s.getRange(`C22:F${gridRows.length+21}`).format.numberFormat="#,##0.000";
  s.freezePanes.freezeRows(3); fit(s); s.getRange("A:A").format.columnWidth=34; s.getRange("C:C").format.columnWidth=32;
}

// Two-factor MCF sensitivity
{
  const s = wb.worksheets.add("MCF Sensitivity"); title(s, "2×2 Arc-pruning by Loader-slot-pricing Sensitivity", 11);
  s.getRange("A3:K3").values=[["Graph variant","Policy","Seed","Throughput (t)","Trips","Facility queue (truck-min)","Dispatch hold (truck-min)","Minimum SOC (%)","Repairs","Replay passed","Config SHA-256"]]; header(s.getRange("A3:K3"));
  const rows=sensitivity.runs.map(r=>[r.graph_variant,r.policy,r.seed,r.kpi.total_tons,r.kpi.completed_trips,r.kpi.truck_queue_min,r.kpi.dispatch_hold_min,r.kpi.minimum_soc_pct,r.kpi.post_assignment_repairs,r.audit.passed,
    r.config_hash]);
  s.getRange(`A4:K${rows.length+3}`).values=rows; body(s.getRange(`A4:K${rows.length+3}`));
  s.getRange(`D4:I${rows.length+3}`).format.numberFormat="#,##0.000";
  const start=rows.length+6;
  s.getRange(`A${start}:F${start}`).values=[["Graph variant","Paired contrast","Mean (t)","95% CI low","95% CI high","Status"]]; header(s.getRange(`A${start}:F${start}`));
  const contrastRows=[];
  for (const [variant, contrasts] of Object.entries(sensitivity.factorial_paired_comparisons)) {
    for (const [name,v] of Object.entries(contrasts)) contrastRows.push([variant,name,v.total_tons.mean,v.total_tons.ci95_low,v.total_tons.ci95_high,"Nominal, unadjusted; fresh paired seeds"]);
  }
  s.getRange(`A${start+1}:F${start+contrastRows.length}`).values=contrastRows; body(s.getRange(`A${start+1}:F${start+contrastRows.length}`));
  s.getRange(`C${start+1}:E${start+contrastRows.length}`).format.numberFormat="#,##0.00";
  const effectStart=start+contrastRows.length+3;
  s.getRange(`A${effectStart}:E${effectStart}`).values=[["Effect on adaptive-minus-fixed gap","Mean (t)","95% CI low","95% CI high","Pairing"]]; header(s.getRange(`A${effectStart}:E${effectStart}`));
  const effectRows=Object.entries(sensitivity.factorial_effects_on_adaptive_minus_fixed_gap||{}).map(([name,v])=>[name,v.mean,v.ci95_low,v.ci95_high,"Same 20 seeds across all four cells"]);
  if (effectRows.length) { s.getRange(`A${effectStart+1}:E${effectStart+effectRows.length}`).values=effectRows; body(s.getRange(`A${effectStart+1}:E${effectStart+effectRows.length}`)); s.getRange(`B${effectStart+1}:D${effectStart+effectRows.length}`).format.numberFormat="#,##0.00"; }
  s.freezePanes.freezeRows(3); fit(s); s.getRange("K:K").format.columnWidth=66;
}

// Locked-protocol confirmation and consistency replay
{
  const s = wb.worksheets.add("Confirmation"); title(s, "Locked-protocol Confirmation and Consistency Replay", 13);
  s.getRange("A3:M3").values=[["Policy","Seed","Throughput (t)","Trips","Facility queue (truck-min)","Load queue (truck-min)","Swap queue (truck-min)","Dispatch hold (truck-min)","Minimum SOC (%)","Post-assignment rechecks","Repairs","Repair breakdown","Replay passed"]];
  header(s.getRange("A3:M3"));
  const rows=confirmation.runs.map(r=>[r.policy,r.seed,r.kpi.total_tons,r.kpi.completed_trips,r.kpi.truck_queue_min,r.kpi.load_queue_min,r.kpi.swap_queue_min,r.kpi.dispatch_hold_min,r.kpi.minimum_soc_pct,r.kpi.post_assignment_rechecks,r.kpi.post_assignment_repairs,JSON.stringify(r.kpi.post_assignment_repair_breakdown||{}),r.audit.passed]);
  s.getRange(`A4:M${rows.length+3}`).values=rows; body(s.getRange(`A4:M${rows.length+3}`));
  s.getRange(`C4:K${rows.length+3}`).format.numberFormat="#,##0.000";
  const start=rows.length+6;
  s.getRange(`A${start}:I${start}`).values=[["Frozen contrast","Mean (t)","95% CI low","95% CI high","MCSE","Raw p","Holm p","FWE reject","Precision target"]];
  header(s.getRange(`A${start}:I${start}`));
  const contrastRows=confirmation.protocol.contrast_family.map(name=>{
    const v=confirmation.paired_comparisons[name].total_tons;
    const inf=confirmation.frozen_contrast_inference[name];
    const precision=confirmation.precision_check[name];
    return [name,v.mean,v.ci95_low,v.ci95_high,v.mcse,inf.raw_two_sided_p,inf.holm_adjusted_p,inf.reject_familywise_0p05,precision.target_met];
  });
  s.getRange(`A${start+1}:I${start+contrastRows.length}`).values=contrastRows; body(s.getRange(`A${start+1}:I${start+contrastRows.length}`));
  s.getRange(`B${start+1}:G${start+contrastRows.length}`).format.numberFormat="#,##0.000000";
  const robustStart=start+contrastRows.length+3;
  s.getRange(`A${robustStart}:G${robustStart}`).values=[["Frozen contrast robust diagnostic","Paired SD","Bootstrap low","Bootstrap high","Exact sign-flip p","Positive pairs","Bootstrap seed"]]; header(s.getRange(`A${robustStart}:G${robustStart}`));
  const robustRows=Object.entries(confirmation.robust_confirmation_diagnostics||{}).map(([name,v])=>[name,v.paired_sd,v.bootstrap_percentile_ci95_low,v.bootstrap_percentile_ci95_high,v.exact_sign_flip_two_sided_p,v.positive_pairs,v.bootstrap_seed]);
  if (robustRows.length) { s.getRange(`A${robustStart+1}:G${robustStart+robustRows.length}`).values=robustRows; body(s.getRange(`A${robustStart+1}:G${robustStart+robustRows.length}`)); s.getRange(`B${robustStart+1}:E${robustStart+robustRows.length}`).format.numberFormat="#,##0.000000"; }
  const auditStart=robustStart+robustRows.length+3;
  const margins=confirmation.independent_audit.minimum_margins_across_runs;
  s.getRange(`A${auditStart}:C${auditStart}`).values=[["Separately implemented consistency replay","Value","Unit / interpretation"]]; header(s.getRange(`A${auditStart}:C${auditStart}`));
  s.getRange(`A${auditStart+1}:C${auditStart+8}`).values=[
    ["All runs passed",confirmation.independent_audit.all_runs_passed,"60 serialized logs"],
    ["Minimum SOC",margins.minimum_soc_pct,"%"],
    ["Minimum transport reserve margin",margins.minimum_transport_reserve_margin_pct,"percentage points"],
    ["Minimum swap-arrival margin",margins.minimum_swap_arrival_margin_pct,"percentage points"],
    ["Minimum return margin",margins.minimum_return_margin_pct,"percentage points"],
    ["Post-assignment rechecks",confirmation.independent_audit.total_post_assignment_rechecks,"count"],
    ["Post-assignment repairs",confirmation.independent_audit.total_post_assignment_repairs,"count"],
    ["Fallback solver calls",confirmation.solver_backend_proof.fallback_backend_calls_total,"count"]
  ]; body(s.getRange(`A${auditStart+1}:C${auditStart+8}`));
  const policyStart=auditStart+11;
  s.getRange(`A${policyStart}:E${policyStart}`).values=[["Policy","Rechecks","Repairs","Repair rate","Transition breakdown"]]; header(s.getRange(`A${policyStart}:E${policyStart}`));
  const policyRows=Object.entries(confirmation.repair_diagnostics).map(([name,v])=>[name,v.rechecks,v.repairs,v.repair_rate,JSON.stringify(v.breakdown)]);
  s.getRange(`A${policyStart+1}:E${policyStart+policyRows.length}`).values=policyRows; body(s.getRange(`A${policyStart+1}:E${policyStart+policyRows.length}`));
  s.getRange(`B${policyStart+1}:C${policyStart+policyRows.length}`).format.numberFormat="#,##0"; s.getRange(`D${policyStart+1}:D${policyStart+policyRows.length}`).format.numberFormat="0.0000%";
  s.freezePanes.freezeRows(3); fit(s); s.getRange("A:A").format.columnWidth=42; s.getRange("L:L").format.columnWidth=48; s.getRange("M:M").format.columnWidth=18;
}

// Compact formula-error scan before export.
const errors = await wb.inspect({kind:"match", searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options:{useRegex:true,maxResults:100}, summary:"formula error scan"});
if (/#REF!|#DIV\/0!|#VALUE!|#NAME\?|#N\/A/.test(errors.ndjson)) throw new Error(errors.ndjson);

await fs.mkdir(path.dirname(outputPath), {recursive:true});
const xlsx = await SpreadsheetFile.exportXlsx(wb);
await xlsx.save(outputPath);

for (const sheetName of ["Protocol","Screening","Run-level Data","Paired Deltas","Main Results","Ablation","Provenance","Paper Tables","Headroom","MCF Sensitivity","Confirmation"]) {
  const preview = await wb.render({sheetName, autoCrop:"all", scale:1, format:"png"});
  await fs.writeFile(path.join(path.dirname(outputPath), `preview_${sheetName.replaceAll(" ","_")}.png`), new Uint8Array(await preview.arrayBuffer()));
}
