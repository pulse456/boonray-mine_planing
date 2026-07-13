const svg = document.getElementById('map');
const statusEl = document.getElementById('status');
const tooltip = document.getElementById('tooltip');
const controls = {
  layerMode: document.getElementById('layerMode'),
  payloadState: document.getElementById('payloadState'),
  direction: document.getElementById('direction'),
  showFacilities: document.getElementById('showFacilities'),
  showRegions: document.getElementById('showRegions'),
  showGps: document.getElementById('showGps'),
};

let data = null;
let projection = null;
let roadElements = [];
let groups = {};
let baseViewBox = [0, 0, 1200, 760];
let viewBox = [...baseViewBox];
let gpsIndex = 0;
let dragging = null;

const NS = 'http://www.w3.org/2000/svg';
const facilityColors = {
  loading_area: ['#d99a24', '#8b5d0b'],
  loading_work_area: ['#d99a24', '#8b5d0b'],
  loading_spot: ['#f1b84e', '#8b5d0b'],
  dump_site: ['#8d5b36', '#5c341d'],
  dump_work_area: ['#a56c42', '#5c341d'],
  unloading_spot: ['#ad764d', '#5c341d'],
  battery_station: ['#2d83b8', '#13537b'],
  battery_swap_position: ['#39a0d0', '#13537b'],
  parking_lot: ['#62a947', '#2d651d'],
  mine_boundary: ['transparent', '#6b756d'],
};

function el(name, attrs = {}) {
  const node = document.createElementNS(NS, name);
  Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
  return node;
}

function fmt(value, digits = 2) {
  return Number.isFinite(value) ? Number(value).toFixed(digits) : '无';
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function colorRamp(t, reverse = false) {
  const x = reverse ? 1 - t : t;
  const hue = 128 - 120 * x;
  return `hsl(${hue}, 64%, 46%)`;
}

function colorForSegment(segment) {
  const mode = controls.layerMode.value;
  const direction = controls.direction.value;
  const payload = controls.payloadState.value;
  const layer = segment.layers[`${payload}_${direction}`];
  if (mode === 'grade') {
    const grade = Math.abs(Number(segment[`grade_${direction}_pct`] || 0));
    return colorRamp(clamp(grade / 12, 0, 1));
  }
  if (!layer) return '#aeb7af';
  if (mode === 'speed') {
    const value = Number(layer.speed_kmh);
    return Number.isFinite(value) ? colorRamp(clamp((value - 5) / 30, 0, 1), true) : '#aeb7af';
  }
  if (mode === 'energy') {
    const value = Number(layer.soc_pct_per_km);
    return Number.isFinite(value) ? colorRamp(clamp(value / 4.5, 0, 1)) : '#aeb7af';
  }
  const samples = Number(layer.samples);
  if (Number.isFinite(samples)) {
    const lightness = 72 - 42 * clamp(Math.log10(samples + 1) / 4, 0, 1);
    return `hsl(205, 70%, ${lightness}%)`;
  }
  return '#aeb7af';
}

function strokeWidthForSegment(segment) {
  const mode = controls.layerMode.value;
  const payload = controls.payloadState.value;
  const direction = controls.direction.value;
  const layer = segment.layers[`${payload}_${direction}`];
  if (mode !== 'samples' || !layer || !layer.samples) return segment.temp_road ? 1.3 : 2.1;
  return 1.2 + clamp(Math.log10(layer.samples + 1) / 4, 0, 1) * 3.2;
}

function makeProjection(bounds) {
  const pad = 44;
  const lonSpan = bounds.max_lon - bounds.min_lon;
  const latSpan = bounds.max_lat - bounds.min_lat;
  const ratio = lonSpan / Math.max(latSpan, 1e-9);
  const width = 1200;
  const height = clamp(width / Math.max(ratio, 0.5), 620, 920);
  baseViewBox = [0, 0, width, height];
  viewBox = [...baseViewBox];
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  return {
    width,
    height,
    x: lon => pad + ((lon - bounds.min_lon) / lonSpan) * innerW,
    y: lat => height - pad - ((lat - bounds.min_lat) / latSpan) * innerH,
  };
}

function polygonPath(points) {
  if (!points || points.length === 0) return '';
  return points.map((p, i) => `${i === 0 ? 'M' : 'L'}${projection.x(p.x)},${projection.y(p.y)}`).join(' ') + ' Z';
}

function centroid(points) {
  if (!points || points.length === 0) return null;
  const sum = points.reduce((acc, p) => [acc[0] + p.x, acc[1] + p.y], [0, 0]);
  return { x: sum[0] / points.length, y: sum[1] / points.length };
}

function addGrid() {
  const bounds = data.bounds;
  const refLat = (bounds.min_lat + bounds.max_lat) / 2;
  const stepM = 150;
  const latStep = stepM / 111320;
  const lonStep = stepM / (111320 * Math.cos(refLat * Math.PI / 180));
  for (let lon = Math.floor(bounds.min_lon / lonStep) * lonStep; lon <= bounds.max_lon; lon += lonStep) {
    groups.grid.appendChild(el('line', { class: 'gridLine', x1: projection.x(lon), y1: 0, x2: projection.x(lon), y2: projection.height }));
  }
  for (let lat = Math.floor(bounds.min_lat / latStep) * latStep; lat <= bounds.max_lat; lat += latStep) {
    groups.grid.appendChild(el('line', { class: 'gridLine', x1: 0, y1: projection.y(lat), x2: projection.width, y2: projection.y(lat) }));
  }
}

function addPolygons(items, className, group) {
  const facilityLabelPoints = [];
  items.forEach(item => {
    const colors = facilityColors[item.category] || ['#8a9b8c', '#58645a'];
    const path = el('path', { class: className, d: polygonPath(item.polygon) });
    if (className === 'facility') {
      path.setAttribute('fill', colors[0]);
      path.setAttribute('stroke', colors[1]);
    }
    path.addEventListener('mousemove', event => showTooltip(event, `${item.category}<br>${item.name || item.uid || ''}<br>type_id=${item.resource_type_id}`));
    path.addEventListener('mouseleave', hideTooltip);
    group.appendChild(path);
    if (className === 'facility') {
      const c = centroid(item.polygon);
      if (c) {
        facilityLabelPoints.push({
          category: item.category,
          x: projection.x(c.x),
          y: projection.y(c.y),
          name: item.name || item.uid || '',
        });
      }
    }
  });
  if (className === 'facility') addClusteredFacilityLabels(facilityLabelPoints, group);
}

function addClusteredFacilityLabels(points, group) {
  const cellW = 82;
  const cellH = 42;
  const clusters = new Map();
  points.forEach(point => {
    const key = `${point.category}:${Math.round(point.x / cellW)}:${Math.round(point.y / cellH)}`;
    if (!clusters.has(key)) clusters.set(key, { category: point.category, x: 0, y: 0, count: 0, names: [] });
    const cluster = clusters.get(key);
    cluster.x += point.x;
    cluster.y += point.y;
    cluster.count += 1;
    if (cluster.names.length < 5) cluster.names.push(point.name);
  });
  clusters.forEach(cluster => {
    const label = el('text', {
      class: `facilityLabel ${cluster.count > 1 ? 'clustered' : ''}`,
      x: cluster.x / cluster.count,
      y: cluster.y / cluster.count,
    });
    label.textContent = cluster.count > 1 ? `${cluster.category} x${cluster.count}` : cluster.category;
    label.addEventListener('mousemove', event => {
      showTooltip(event, `${cluster.category}<br>合并标签数量：${cluster.count}<br>${cluster.names.filter(Boolean).join('<br>')}`);
    });
    label.addEventListener('mouseleave', hideTooltip);
    group.appendChild(label);
  });
}

function addRoads() {
  roadElements = data.segments.map(segment => {
    const line = el('line', {
      class: 'road',
      x1: projection.x(segment.x1),
      y1: projection.y(segment.y1),
      x2: projection.x(segment.x2),
      y2: projection.y(segment.y2),
    });
    line.addEventListener('mousemove', event => showTooltip(event, tooltipHtml(segment)));
    line.addEventListener('mouseleave', hideTooltip);
    groups.roads.appendChild(line);
    return { line, segment };
  });
}

function tooltipHtml(segment) {
  const payload = controls.payloadState.value;
  const direction = controls.direction.value;
  const layer = segment.layers[`${payload}_${direction}`];
  return [
    `<strong>${segment.segment_id}</strong>`,
    `lane: ${segment.lane_uid}`,
    `distance: ${fmt(segment.distance_m, 1)} m`,
    `grade ${direction}: ${fmt(segment[`grade_${direction}_pct`], 2)} %`,
    layer ? `speed p50: ${fmt(layer.speed_kmh, 1)} km/h` : 'speed p50: 无校准',
    layer ? `SOC: ${fmt(layer.soc_pct_per_km, 3)} %/km` : 'SOC: 无校准',
    layer ? `samples: ${layer.samples}` : '',
    layer ? `task: ${layer.task_type_id} ${layer.task_semantic}` : '',
  ].filter(Boolean).join('<br>');
}

function addGps() {
  data.gps_sample.forEach(point => {
    groups.gps.appendChild(el('circle', {
      class: 'gpsPoint',
      cx: projection.x(point.longitude),
      cy: projection.y(point.latitude),
      r: 1.5,
    }));
  });
  groups.runner = el('circle', { class: 'gpsRunner', r: 5, cx: 0, cy: 0 });
  groups.gps.appendChild(groups.runner);
  setInterval(() => {
    if (!data || !controls.showGps.checked || data.gps_sample.length === 0) return;
    const p = data.gps_sample[gpsIndex % data.gps_sample.length];
    groups.runner.setAttribute('cx', projection.x(p.longitude));
    groups.runner.setAttribute('cy', projection.y(p.latitude));
    gpsIndex += 5;
  }, 90);
}

function renderStyles() {
  roadElements.forEach(({ line, segment }) => {
    line.setAttribute('stroke', colorForSegment(segment));
    line.setAttribute('stroke-width', strokeWidthForSegment(segment));
    line.setAttribute('opacity', segment.layers[`${controls.payloadState.value}_${controls.direction.value}`] ? '0.92' : '0.42');
  });
  groups.facilities.style.display = controls.showFacilities.checked ? '' : 'none';
  groups.regions.style.display = controls.showRegions.checked ? '' : 'none';
  groups.gps.style.display = controls.showGps.checked ? '' : 'none';
  document.getElementById('mapTitle').textContent = `${controls.layerMode.options[controls.layerMode.selectedIndex].text} / ${controls.payloadState.value} / ${controls.direction.value}`;
}

function renderKpis() {
  const m = data.metadata;
  const match = m.match_summary || {};
  const items = [
    ['道路段', m.segment_count],
    ['设施', m.facility_count],
    ['区域', m.region_count],
    ['任务', match.tasks],
    ['移动点匹配率', `${((match.matched_rate_over_moving || 0) * 100).toFixed(2)}%`],
    ['GPS样本', m.gps_sample_count],
  ];
  document.getElementById('kpis').innerHTML = items.map(([label, value]) => `<div class="kpi"><strong>${value ?? '无'}</strong><span>${label}</span></div>`).join('');
}

function renderTaskCards() {
  const mapping = data.task_type_mapping || {};
  const summary = data.task_type_summary || {};
  document.getElementById('taskCards').innerHTML = Object.keys(summary).sort().map(typeId => {
    const s = summary[typeId];
    const m = mapping[typeId] || {};
    const route = s.top_routes ? Object.keys(s.top_routes)[0] : '';
    return `<article class="taskCard">
      <div class="head"><strong>${typeId} ${m.semantic || ''}</strong><small>${m.payload_state || ''}</small></div>
      <p>任务数 ${s.task_count}，均值 ${fmt(s.duration_min_mean, 1)} min，${fmt(s.odometer_delta_mean, 2)} km</p>
      <p>SOC ${fmt(s.soc_drop_pct_per_km_mean, 3)} %/km，海拔变化 ${fmt(s.altitude_delta_m_mean, 1)} m</p>
      <p>主路线：${route}</p>
    </article>`;
  }).join('');
}

function showTooltip(event, html) {
  tooltip.innerHTML = html;
  tooltip.classList.remove('hidden');
  tooltip.style.left = `${event.clientX + 14}px`;
  tooltip.style.top = `${event.clientY + 14}px`;
}

function hideTooltip() {
  tooltip.classList.add('hidden');
}

function setViewBox(next) {
  viewBox = next;
  svg.setAttribute('viewBox', viewBox.join(' '));
}

function bindMapInteractions() {
  document.getElementById('fitBtn').addEventListener('click', () => setViewBox([...baseViewBox]));
  svg.addEventListener('wheel', event => {
    event.preventDefault();
    const scale = event.deltaY > 0 ? 1.12 : 0.88;
    const rect = svg.getBoundingClientRect();
    const mx = viewBox[0] + (event.clientX - rect.left) / rect.width * viewBox[2];
    const my = viewBox[1] + (event.clientY - rect.top) / rect.height * viewBox[3];
    const nx = mx - (mx - viewBox[0]) * scale;
    const ny = my - (my - viewBox[1]) * scale;
    setViewBox([nx, ny, viewBox[2] * scale, viewBox[3] * scale]);
  }, { passive: false });
  svg.addEventListener('pointerdown', event => {
    dragging = { x: event.clientX, y: event.clientY, viewBox: [...viewBox] };
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener('pointermove', event => {
    if (!dragging) return;
    const rect = svg.getBoundingClientRect();
    const dx = (event.clientX - dragging.x) / rect.width * dragging.viewBox[2];
    const dy = (event.clientY - dragging.y) / rect.height * dragging.viewBox[3];
    setViewBox([dragging.viewBox[0] - dx, dragging.viewBox[1] - dy, dragging.viewBox[2], dragging.viewBox[3]]);
  });
  svg.addEventListener('pointerup', () => { dragging = null; });
  svg.addEventListener('pointercancel', () => { dragging = null; });
}

function initSvg() {
  svg.innerHTML = '';
  projection = makeProjection(data.bounds);
  setViewBox([...baseViewBox]);
  groups.grid = el('g');
  groups.regions = el('g');
  groups.roads = el('g');
  groups.facilities = el('g');
  groups.gps = el('g');
  svg.append(groups.grid, groups.regions, groups.roads, groups.facilities, groups.gps);
  addGrid();
  addPolygons(data.regions, 'region', groups.regions);
  addRoads();
  addPolygons(data.facilities, 'facility', groups.facilities);
  addGps();
}

async function main() {
  data = await fetch('viewer_data.json', { cache: 'no-store' }).then(resp => resp.json());
  initSvg();
  renderKpis();
  renderTaskCards();
  renderStyles();
  bindMapInteractions();
  Object.values(controls).forEach(control => control.addEventListener('change', renderStyles));
  statusEl.textContent = `已加载 ${data.metadata.segment_count} 段道路，移动点匹配率 ${(data.metadata.match_summary.matched_rate_over_moving * 100).toFixed(2)}%`;
}

main().catch(error => {
  console.error(error);
  statusEl.textContent = `加载失败：${error.message}`;
});
