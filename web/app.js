const canvas = document.getElementById("map");
const ctx = canvas.getContext("2d");
const ui = {
  policy: document.getElementById("policy"), truckType: document.getElementById("truckType"), payload: document.getElementById("payload"), direction: document.getElementById("direction"), play: document.getElementById("play"),
  timeSlider: document.getElementById("timeSlider"), timeText: document.getElementById("timeText"), totalTons: document.getElementById("totalTons"), coalTons: document.getElementById("coalTons"), spoilTons: document.getElementById("spoilTons"),
  truckQueue: document.getElementById("truckQueue"), swapQueue: document.getElementById("swapQueue"), returned: document.getElementById("returned"), movingCount: document.getElementById("movingCount"), serviceCount: document.getElementById("serviceCount"),
  queueCount: document.getElementById("queueCount"), depotCount: document.getElementById("depotCount"), readyCount: document.getElementById("readyCount"), otherCount: document.getElementById("otherCount"), stateTotal: document.getElementById("stateTotal"), avgSoc: document.getElementById("avgSoc"),
  saveConfig: document.getElementById("saveConfig"), runConfig: document.getElementById("runConfig"), configStatus: document.getElementById("configStatus")
};
const cfgInputs = {
  forceSwapSoc: ["basic_rule", "force_swap_soc_pct"], preventiveSwapSoc: ["basic_rule", "preventive_swap_soc_pct"], reserveSoc: ["basic_rule", "reserve_soc_pct"], preventiveQueueLimit: ["basic_rule", "preventive_queue_limit"],
  swapEntryMin: ["service_times", "swap_entry_min"], swapMin: ["service_times", "swap_min"], swapExitMin: ["service_times", "swap_exit_min"], loadingTimeMin: ["service_times", "loading_time_min"],
  batterySlots: ["swap_station", "battery_slots"], initialFullBatteries: ["swap_station", "initial_full_batteries"], chargeParallelLimit: ["swap_station", "charge_parallel_limit"], shiftMinutes: ["scenario", "shift_minutes"], dispatchStopBeforeEnd: ["scenario", "dispatch_stop_before_shift_end_min"], maxExtraReturnMin: ["output", "max_extra_return_min"]
};
let scenario = null, traces = {}, currentTrace = null, config = null;
let frameIndex = 0, playing = false, lastTick = performance.now();
const scale = { pad: 28 };

async function loadData() {
  config = await loadConfig();
  fillConfigForm();
  scenario = await fetchJson(`../data/scenario.json?ts=${Date.now()}`);
  traces.smart = await fetchJson(`../data/simulation_smart.json?ts=${Date.now()}`);
  traces.basic = await fetchJson(`../data/simulation_basic.json?ts=${Date.now()}`);
  setTrace(ui.policy.value);
  draw();
}

async function loadConfig() {
  try { return await fetchJson(`/api/config?ts=${Date.now()}`); }
  catch { return await fetchJson(`../data/simulation_config.json?ts=${Date.now()}`); }
}
async function fetchJson(path, options) {
  const response = await fetch(path, { cache: "no-store", ...(options || {}) });
  if (!response.ok) throw new Error(`无法加载 ${path}`);
  return response.json();
}
function setStatus(text, kind = "") { ui.configStatus.textContent = text; ui.configStatus.className = `configStatus ${kind}`; }
function fillConfigForm() {
  for (const [id, path] of Object.entries(cfgInputs)) {
    const el = document.getElementById(id);
    el.value = config[path[0]][path[1]];
  }
}
function readConfigForm() {
  const next = structuredClone(config);
  for (const [id, path] of Object.entries(cfgInputs)) {
    const el = document.getElementById(id);
    const raw = Number(el.value);
    next[path[0]][path[1]] = Number.isInteger(config[path[0]][path[1]]) ? Math.round(raw) : raw;
  }
  return next;
}
async function saveConfigOnly() {
  config = readConfigForm();
  try {
    const response = await fetchJson("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(config) });
    config = response.config;
    fillConfigForm();
    setStatus("已保存到 data/simulation_config.json。重新仿真后结果才会变化。", "ok");
  } catch (err) {
    setStatus("保存失败：请用 py -m src.server 启动本地服务，而不是普通 http.server。", "error");
  }
}
async function runWithConfig() {
  config = readConfigForm();
  ui.runConfig.disabled = true;
  setStatus("正在重新仿真，通常需要几十秒...", "");
  try {
    const response = await fetchJson("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(config) });
    config = response.config;
    await loadData();
    frameIndex = 0;
    setTrace(ui.policy.value);
    setStatus("仿真完成，页面已刷新最新结果。", "ok");
  } catch (err) {
    setStatus(`重新仿真失败：${err.message}`, "error");
  } finally {
    ui.runConfig.disabled = false;
  }
}

function setTrace(policy) {
  currentTrace = traces[policy];
  frameIndex = Math.min(frameIndex, currentTrace.trace.length - 1);
  ui.timeSlider.max = currentTrace.trace.length - 1;
  ui.timeSlider.value = frameIndex;
  updateKpi();
}
function project(x, y) {
  const w = scenario.metadata.map_width_m, h = scenario.metadata.map_height_m;
  const s = Math.min((canvas.width - scale.pad * 2) / w, (canvas.height - scale.pad * 2) / h);
  return { x: scale.pad + x * s, y: scale.pad + y * s, s };
}
function draw() { if (!scenario || !currentTrace) return; ctx.clearRect(0, 0, canvas.width, canvas.height); drawCells(); drawSpeedLayer(); drawFacilities(); drawTrucks(); updateCurrentState(); }
function drawCells() {
  const cellSize = scenario.metadata.grid_cell_m, p0 = project(0, 0), p1 = project(cellSize, cellSize), size = Math.max(1, p1.x - p0.x);
  for (const cell of scenario.grid_cells) { const p = project(cell.x, cell.y), shade = Math.max(226, Math.min(244, 238 - (cell.elevation_m - 1060) * 0.16)); ctx.fillStyle = cell.kind === "road" ? "#e1e7dc" : `rgb(${shade},${shade + 3},${shade - 6})`; ctx.fillRect(p.x, p.y, size + 0.3, size + 0.3); }
}
function speedColor(speed) { const t = Math.max(0, Math.min(1, (speed - 12) / 33)); return `rgb(${Math.round(190 * (1 - t) + 45 * t)},${Math.round(54 * (1 - t) + 150 * t)},${Math.round(45 * (1 - t) + 70 * t)})`; }
function layerKey() { return `${ui.truckType.value}_${ui.payload.value}_${ui.direction.value}`; }
function drawSpeedLayer() {
  const layer = scenario.speed_layers[layerKey()] || scenario.speed_layers.dn145_loaded_ab;
  ctx.lineCap = "round";
  for (const seg of layer) { const a = project(seg.x1, seg.y1), b = project(seg.x2, seg.y2); ctx.strokeStyle = speedColor(seg.speed_kmh); ctx.lineWidth = 4.5; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke(); }
}
function drawFacilities() {
  drawNode("DEPOT", "停车场", "#5b8f3a", "square", 18); drawNode("COAL", "卸煤点", "#1f2722", "square", 18); drawNode("SPOIL", "排土场", "#7c3f13", "square", 18);
  for (const station of scenario.facilities.swap_stations) drawNode(station.node_id, station.id, "#2176a8", "station", 15);
  for (const shovel of scenario.facilities.shovels) drawNode(shovel.node_id, `${shovel.id} ${shovel.material === "coal" ? "煤" : "土"}`, "#d59f23", "circle", 14);
}
function drawNode(nodeId, label, color, shape, radius) {
  const node = scenario.nodes[nodeId], p = project(node.x, node.y); ctx.fillStyle = color; ctx.strokeStyle = "#fff"; ctx.lineWidth = 2;
  if (shape === "circle") { ctx.beginPath(); ctx.arc(p.x, p.y, radius, 0, Math.PI * 2); ctx.fill(); ctx.stroke(); }
  else { ctx.beginPath(); ctx.roundRect(p.x - radius, p.y - radius, radius * 2, radius * 2, shape === "station" ? 6 : 2); ctx.fill(); ctx.stroke(); }
  ctx.fillStyle = "#18211b"; ctx.font = "12px Microsoft YaHei, sans-serif"; ctx.fillText(label, p.x + radius + 4, p.y - 4);
}
function truckColor(truck) { if (truck.payload_t > 0 && truck.task === "coal") return "#1f2722"; if (truck.payload_t > 0 && truck.task === "spoil") return "#7c3f13"; if (truck.soc_pct < 30) return "#bd3e34"; return truck.truck_type === "dn145" ? "#1864ab" : "#4c8fe8"; }
function drawTrucks() {
  const frame = currentTrace.trace[frameIndex];
  for (const truck of frame.trucks) { const p = project(truck.x, truck.y); ctx.fillStyle = truckColor(truck); ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(p.x, p.y, truck.truck_type === "dn145" ? 4.4 : 3.8, 0, Math.PI * 2); ctx.fill(); ctx.stroke(); }
}
function updateKpi() {
  const k = currentTrace.kpi; ui.totalTons.textContent = `${Math.round(k.total_tons || 0).toLocaleString()} t`; ui.coalTons.textContent = `${Math.round(k.coal_tons || 0).toLocaleString()} t`; ui.spoilTons.textContent = `${Math.round(k.spoil_tons || 0).toLocaleString()} t`; ui.truckQueue.textContent = `${((k.truck_queue_min || 0) / 60).toFixed(1)} h`; ui.swapQueue.textContent = `${((k.swap_queue_min || 0) / 60).toFixed(1)} h`; ui.returned.textContent = `${k.returned_to_depot || 0}/${k.truck_count || 100}`;
}
function updateCurrentState() {
  const frame = currentTrace.trace[frameIndex], minute = frame.minute, groups = frame.state_groups || {};
  ui.timeText.textContent = `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(Math.floor(minute % 60)).padStart(2, "0")}`;
  ui.movingCount.textContent = groups.on_road ?? frame.trucks.filter(t => t.state === "moving").length;
  ui.serviceCount.textContent = groups.service ?? frame.trucks.filter(t => ["loading", "dumping", "swapping"].includes(t.state)).length;
  ui.queueCount.textContent = groups.queue ?? frame.trucks.filter(t => t.state.startsWith("queue")).length;
  ui.depotCount.textContent = groups.depot ?? frame.trucks.filter(t => t.state === "depot").length;
  ui.readyCount.textContent = groups.ready ?? frame.trucks.filter(t => t.state === "ready").length;
  ui.otherCount.textContent = groups.other ?? 0;
  ui.stateTotal.textContent = `${groups.total ?? frame.trucks.length}/100`;
  const avg = frame.trucks.reduce((sum, t) => sum + t.soc_pct, 0) / frame.trucks.length; ui.avgSoc.textContent = `${avg.toFixed(1)}%`;
}
function loop(now) { if (playing && currentTrace && now - lastTick > 180) { frameIndex += 1; if (frameIndex >= currentTrace.trace.length) { frameIndex = currentTrace.trace.length - 1; playing = false; ui.play.textContent = "播放"; } ui.timeSlider.value = frameIndex; draw(); lastTick = now; } requestAnimationFrame(loop); }
ui.policy.addEventListener("change", () => { setTrace(ui.policy.value); draw(); }); ui.truckType.addEventListener("change", draw); ui.payload.addEventListener("change", draw); ui.direction.addEventListener("change", draw); ui.timeSlider.addEventListener("input", () => { frameIndex = Number(ui.timeSlider.value); draw(); }); ui.play.addEventListener("click", () => { playing = !playing; ui.play.textContent = playing ? "暂停" : "播放"; lastTick = performance.now(); });
ui.saveConfig.addEventListener("click", saveConfigOnly); ui.runConfig.addEventListener("click", runWithConfig);
loadData().then(() => requestAnimationFrame(loop)).catch(err => { ctx.font = "18px Microsoft YaHei, sans-serif"; ctx.fillStyle = "#bd3e34"; ctx.fillText("数据加载失败：请先运行 py -m src.run_pipeline，或用 py -m src.server 打开页面", 40, 60); console.error(err); });

