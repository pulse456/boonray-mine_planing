import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [validationPath, ablationPath, summaryPath, outputPath] = process.argv.slice(2);
if (!outputPath) throw new Error("usage: node build_results_workbook.mjs validation.json ablation.json summary.json output.xlsx");

const validation = JSON.parse(await fs.readFile(validationPath, "utf8"));
const ablation = JSON.parse(await fs.readFile(ablationPath, "utf8"));
const summary = JSON.parse(await fs.readFile(summaryPath, "utf8"));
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
    ["Statistical interval", "Paired Student t 95% CI"]];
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
  const heads=["Policy","Throughput (t)","Trips","Facility queue (min)","Load queue (min)","Swap queue (min)","Dispatch hold (min)","Minimum SOC (%)","P50 (ms)","P95 (ms)","Throughput vs Rolling"];
  s.getRange("A3:K3").values=[heads]; header(s.getRange("A3:K3"));
  const order=["rolling","layer11_refined","layer12_adaptive"];
  const rows=order.map((p,i)=>{const v=summary.main_results[p]; return [p,v.total_tons,v.completed_trips,v.truck_queue_min,v.load_queue_min,v.swap_queue_min,v.dispatch_hold_min,v.minimum_soc_pct,v.decision_time_p50_ms,v.decision_time_p95_ms,null];});
  s.getRange("A4:J6").values=rows.map(r=>r.slice(0,10));
  s.getRange("K4").formulas=[["=0"]]; s.getRange("K5").formulas=[["=(B5-$B$4)/$B$4"]]; s.getRange("K6").formulas=[["=(B6-$B$4)/$B$4"]];
  body(s.getRange("A4:K6")); s.getRange("B4:J6").format.numberFormat="#,##0.00"; s.getRange("K4:K6").format.numberFormat="0.00%";
  s.getRange("A8:D8").values=[["Key paired comparison","Mean","CI low","CI high"]]; header(s.getRange("A8:D8"));
  const d=validation.paired_deltas.layer12_adaptive_vs_layer11_refined;
  const cw=summary.derived.layer12_vs_layer11_combined_wait_min;
  const pr=[["Throughput (t)",d.total_tons.mean,d.total_tons.ci95_low,d.total_tons.ci95_high],["Dispatch hold (min)",d.dispatch_hold_min.mean,d.dispatch_hold_min.ci95_low,d.dispatch_hold_min.ci95_high],["Facility queue (min)",d.truck_queue_min.mean,d.truck_queue_min.ci95_low,d.truck_queue_min.ci95_high],["Facility queue + hold (min)",cw.mean,cw.ci95_low,cw.ci95_high]];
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
  s.getRange("A3:I3").values=[["Policy","Throughput (t)","Trips","Facility queue","Load queue","Swap queue","Dispatch hold","Min SOC (%)","Safe runs"]]; header(s.getRange("A3:I3"));
  const order=["rolling","layer11_refined","layer12_adaptive"];
  const rows=order.map(p=>{const v=summary.main_results[p]; return [p,v.total_tons,v.completed_trips,v.truck_queue_min,v.load_queue_min,v.swap_queue_min,v.dispatch_hold_min,v.minimum_soc_pct,"20/20"];});
  s.getRange("A4:I6").values=rows; body(s.getRange("A4:I6")); s.getRange("B4:H6").format.numberFormat="#,##0.00";
  s.getRange("A8:E8").values=[["Layer12 vs Fixed-window","Mean","95% CI low","95% CI high","Interpretation"]]; header(s.getRange("A8:E8"));
  const d=validation.paired_deltas.layer12_adaptive_vs_layer11_refined;
  const cw=summary.derived.layer12_vs_layer11_combined_wait_min;
  s.getRange("A9:E12").values=[
    ["Throughput (t)",d.total_tons.mean,d.total_tons.ci95_low,d.total_tons.ci95_high,"Positive values favor Layer12"],
    ["Dispatch hold (min)",d.dispatch_hold_min.mean,d.dispatch_hold_min.ci95_low,d.dispatch_hold_min.ci95_high,"Negative values favor Layer12"],
    ["Facility queue (min)",d.truck_queue_min.mean,d.truck_queue_min.ci95_low,d.truck_queue_min.ci95_high,"Reports physical waiting"],
    ["Facility queue + hold (min)",cw.mean,cw.ci95_low,cw.ci95_high,"Negative values favor Layer12"]];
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
    s.getRange("A18:I18").values=[["Fixed control","Throughput (t)","Trips","Facility queue","Load queue","Swap queue","Dispatch hold","Min SOC (%)","Safe runs"]]; header(s.getRange("A18:I18"));
    s.getRange("A19:I20").values=[
      [`Selected ${selected.toFixed(3)}-min fixed`,hs.tuned_fixed.total_tons_mean,hs.tuned_fixed.completed_trips_mean,hs.tuned_fixed.truck_queue_min_mean,hs.tuned_fixed.load_queue_min_mean,hs.tuned_fixed.swap_queue_min_mean,hs.tuned_fixed.dispatch_hold_min_mean,hs.tuned_fixed.minimum_soc_pct_mean,"20/20"],
      ["Post-hoc nominal 0.464-min fixed",hs.matched_0p464_fixed.total_tons_mean,hs.matched_0p464_fixed.completed_trips_mean,hs.matched_0p464_fixed.truck_queue_min_mean,hs.matched_0p464_fixed.load_queue_min_mean,hs.matched_0p464_fixed.swap_queue_min_mean,hs.matched_0p464_fixed.dispatch_hold_min_mean,hs.matched_0p464_fixed.minimum_soc_pct_mean,"20/20"]
    ]; body(s.getRange("A19:I20")); s.getRange("B19:H20").format.numberFormat="#,##0.00";
  }
  fit(s);
}

// Compact formula-error scan before export.
const errors = await wb.inspect({kind:"match", searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options:{useRegex:true,maxResults:100}, summary:"formula error scan"});
if (/#REF!|#DIV\/0!|#VALUE!|#NAME\?|#N\/A/.test(errors.ndjson)) throw new Error(errors.ndjson);

await fs.mkdir(path.dirname(outputPath), {recursive:true});
const xlsx = await SpreadsheetFile.exportXlsx(wb);
await xlsx.save(outputPath);

for (const sheetName of ["Protocol","Screening","Run-level Data","Paired Deltas","Main Results","Ablation","Provenance","Paper Tables"]) {
  const preview = await wb.render({sheetName, autoCrop:"all", scale:1, format:"png"});
  await fs.writeFile(path.join(path.dirname(outputPath), `preview_${sheetName.replaceAll(" ","_")}.png`), new Uint8Array(await preview.arrayBuffer()));
}
