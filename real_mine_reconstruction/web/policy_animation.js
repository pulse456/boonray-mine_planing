const SVG_NS = "http://www.w3.org/2000/svg";
const WIDTH = 1000;
const HEIGHT = 740;
const PAD = 54;

const stateText = {
  to_loader: "去挖机",
  queue_load: "装车排队",
  loading: "装车",
  loaded_haul: "重载运输",
  queue_dump: "卸载排队",
  dumping: "卸载",
  to_swap: "去换电",
  queue_swap: "换电排队",
  swapping: "换电",
  idle: "空闲",
};

let data = null;
let currentMinute = 0;
let playing = false;
let timer = null;
let mapProjection = null;

const playBtn = document.getElementById("playBtn");
const timeSlider = document.getElementById("timeSlider");
const timeText = document.getElementById("timeText");
const speedSelect = document.getElementById("speedSelect");
const summary = document.getElementById("summary");
const dataFile = new URLSearchParams(window.location.search).get("data") || "policy_animation_data.json";

function el(name, attrs = {}, text = "") {
  const node = document.createElementNS(SVG_NS, name);
  Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
  if (text) node.textContent = text;
  return node;
}

function buildProjection(bounds) {
  const lonSpan = Math.max(1e-9, bounds.max_lon - bounds.min_lon);
  const latSpan = Math.max(1e-9, bounds.max_lat - bounds.min_lat);
  const scale = Math.min((WIDTH - PAD * 2) / lonSpan, (HEIGHT - PAD * 2) / latSpan);
  const usedW = lonSpan * scale;
  const usedH = latSpan * scale;
  const x0 = (WIDTH - usedW) / 2;
  const y0 = (HEIGHT - usedH) / 2;
  return {
    x: (lon) => x0 + (lon - bounds.min_lon) * scale,
    y: (lat) => y0 + usedH - (lat - bounds.min_lat) * scale,
  };
}

function sx(x) {
  if (mapProjection && Math.abs(x) > 1) return mapProjection.x(x);
  return PAD + x * (WIDTH - PAD * 2);
}

function sy(y) {
  if (mapProjection && Math.abs(y) > 1) return mapProjection.y(y);
  return PAD + y * (HEIGHT - PAD * 2);
}

function formatTime(minute) {
  const h = Math.floor(minute / 60);
  const m = Math.floor(minute % 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function metric(label, value, suffix = "") {
  return `<div class="metric"><b>${value}${suffix}</b><span>${label}</span></div>`;
}

function allResources(resources) {
  return [
    resources.parking,
    ...resources.shovels,
    ...resources.stations,
    resources.coal_dump,
    resources.spoil_dump,
  ];
}

function getResource(resources, id) {
  return allResources(resources).find((item) => item.id === id);
}

function drawRoad(svg, from, to, extraClass = "") {
  svg.appendChild(el("line", {
    class: `road ${extraClass}`.trim(),
    x1: sx(from.x),
    y1: sy(from.y),
    x2: sx(to.x),
    y2: sy(to.y),
  }));
}

function drawRealRoads(svg) {
  const realMap = data.real_map;
  if (!realMap || !realMap.polylines) return false;
  realMap.polylines.forEach((lane) => {
    if (!lane.points || lane.points.length < 2) return;
    const points = lane.points.map((point) => `${sx(point[0]).toFixed(1)},${sy(point[1]).toFixed(1)}`).join(" ");
    svg.appendChild(el("polyline", {
      class: "road",
      points,
      "data-lane": lane.lane_uid,
    }));
  });
  return true;
}

function drawSyntheticConnectorRoads(svg, resources) {
  const parking = resources.parking;
  const coalDump = resources.coal_dump;
  const spoilDump = resources.spoil_dump;

  resources.stations.forEach((station) => drawRoad(svg, parking, station, "connector"));
  resources.shovels.forEach((shovel) => {
    const station = resources.stations[Math.min(resources.stations.length - 1, Math.floor((shovel.x - 0.12) / 0.16))];
    drawRoad(svg, station || parking, shovel, "connector");
    drawRoad(svg, shovel, shovel.material === "coal" ? coalDump : spoilDump, "connector");
  });
  resources.stations.forEach((station, index) => {
    if (index > 0) drawRoad(svg, resources.stations[index - 1], station, "connector");
  });
  drawRoad(svg, resources.stations[resources.stations.length - 1], coalDump, "connector");
  drawRoad(svg, resources.stations[resources.stations.length - 1], spoilDump, "connector");
}

function drawStaticMap(svg, resources) {
  svg.innerHTML = "";
  svg.setAttribute("viewBox", `0 0 ${WIDTH} ${HEIGHT}`);

  if (!drawRealRoads(svg)) drawSyntheticConnectorRoads(svg, resources);

  allResources(resources).forEach((resource) => {
    const size = resource.type === "parking" || resource.type === "dump" ? 18 : 14;
    const shape = el("rect", {
      class: `node ${resource.type}`,
      x: sx(resource.x) - size / 2,
      y: sy(resource.y) - size / 2,
      width: size,
      height: size,
      rx: 3,
    });
    if (resource.type === "shovel") {
      shape.setAttribute("rx", 999);
    }
    svg.appendChild(shape);
    svg.appendChild(el("text", {
      class: "nodeLabel",
      x: sx(resource.x) + 12,
      y: sy(resource.y) - 10,
    }, resource.label));
  });

  svg.appendChild(el("g", { class: "vehiclesLayer" }));
}

function renderVehicles(svg, snapshot) {
  const layer = svg.querySelector(".vehiclesLayer");
  layer.innerHTML = "";
  snapshot.vehicles.forEach((truck) => {
    const jitter = Number(truck.jitter_px || 0);
    const x = sx(truck.x) + jitter;
    const y = sy(truck.y) + jitter;
    const group = el("g");
    const radius = truck.truck_type === "dn145" ? 8 : 6.5;
    group.appendChild(el("circle", {
      class: `vehicle ${truck.state}`,
      cx: x,
      cy: y,
      r: radius,
    }));
    group.appendChild(el("text", {
      class: "truckLabel",
      x,
      y: y + 3,
    }, truck.truck_id.replace("T", "")));
    group.appendChild(el("title", {}, `${truck.truck_id} ${truck.truck_type} ${stateText[truck.state] || truck.state}`));
    layer.appendChild(group);
  });
}

function snapshotFor(policy, minute) {
  const snapshots = data.policies[policy].snapshots;
  const step = data.metadata.time_step_minutes;
  const index = Math.min(snapshots.length - 1, Math.max(0, Math.round(minute / step)));
  return snapshots[index];
}

function renderKpis(containerId, snapshot, finalKpi) {
  const node = document.getElementById(containerId);
  node.innerHTML = [
    metric("累计吨数", snapshot.kpi.total_tons.toLocaleString(), " t"),
    metric("完成趟数", snapshot.kpi.completed_trips),
    metric("排队时间", snapshot.kpi.truck_queue_min.toLocaleString(), " min"),
    metric("换电次数", snapshot.kpi.swap_count),
  ].join("");
  node.title = `最终：${finalKpi.total_tons} t，${finalKpi.completed_trips} 趟，排队 ${finalKpi.truck_queue_min} min`;
}

function renderSummary() {
  const improvement = data.improvement;
  summary.innerHTML = [
    metric("滚动优化多运", improvement.total_tons_delta.toLocaleString(), " t"),
    metric("产量提升", improvement.total_tons_pct, "%"),
    metric("多完成趟数", improvement.completed_trips_delta),
    metric("少排队时间", Math.abs(improvement.truck_queue_min_delta).toLocaleString(), " min"),
    metric("排队降幅", improvement.truck_queue_min_pct, "%"),
  ].join("");
}

function render() {
  const basicSnapshot = snapshotFor("basic", currentMinute);
  const rollingSnapshot = snapshotFor("rolling", currentMinute);
  timeText.textContent = formatTime(currentMinute);
  timeSlider.value = currentMinute;
  renderVehicles(document.getElementById("basicMap"), basicSnapshot);
  renderVehicles(document.getElementById("rollingMap"), rollingSnapshot);
  renderKpis("basicKpis", basicSnapshot, data.policies.basic.final_kpi);
  renderKpis("rollingKpis", rollingSnapshot, data.policies.rolling.final_kpi);
}

function stop() {
  playing = false;
  playBtn.textContent = "播放";
  if (timer) clearInterval(timer);
  timer = null;
}

function play() {
  playing = true;
  playBtn.textContent = "暂停";
  const tickMs = 500 / Number(speedSelect.value);
  if (timer) clearInterval(timer);
  timer = setInterval(() => {
    currentMinute += data.metadata.time_step_minutes;
    if (currentMinute > data.metadata.shift_minutes) {
      currentMinute = data.metadata.shift_minutes;
      render();
      stop();
      return;
    }
    render();
  }, tickMs);
}

function bindControls() {
  playBtn.addEventListener("click", () => {
    if (playing) {
      stop();
    } else {
      if (currentMinute >= data.metadata.shift_minutes) currentMinute = 0;
      play();
    }
  });
  timeSlider.addEventListener("input", (event) => {
    currentMinute = Number(event.target.value);
    render();
  });
  speedSelect.addEventListener("change", () => {
    if (playing) play();
  });
}

async function init() {
  const response = await fetch(dataFile);
  if (!response.ok) {
    throw new Error(`Cannot load ${dataFile}: HTTP ${response.status}`);
  }
  data = await response.json();
  const title = document.querySelector("h1");
  if (title && data.metadata?.truck_count) title.textContent = `${data.metadata.truck_count} 车真实路网调度策略对比`;
  if (data.real_map?.bounds) mapProjection = buildProjection(data.real_map.bounds);
  timeSlider.max = data.metadata.shift_minutes;
  timeSlider.step = data.metadata.time_step_minutes;
  drawStaticMap(document.getElementById("basicMap"), data.resources);
  drawStaticMap(document.getElementById("rollingMap"), data.resources);
  renderSummary();
  bindControls();
  render();
}

init().catch((error) => {
  summary.innerHTML = `<div class="metric"><b>加载失败</b><span>${error.message}</span></div>`;
});
