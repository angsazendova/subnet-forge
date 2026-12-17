import {defaults, mechanisms, simulate} from "./engine.mjs";

const el = id => document.getElementById(id);
const labels = {none: "No defense", "commit-reveal": "Commit-reveal", "bond-penalty": "Bond penalty"};
const pct = value => (value * 100).toFixed(1) + "%";
const ratio = value => value === null ? "n/a" : value.toFixed(3) + "×";
const fields = [
  ["honest", "Honest validators", 1, 12, 1], ["copiers", "Copying validators", 1, 12, 1],
  ["tempos", "Measured tempos", 2, 100, 1], ["delay", "Reveal delay (tempos)", 1, 16, 1],
  ["lag", "Additional copier lag", 0, 16, 1], ["noise", "Copier noise", 0, 1, 0.01],
  ["volatility", "Quality volatility", 0, 1, 0.01], ["seed", "Random seed", 0, 255, 1],
];

function element(tag, text, parent, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  parent?.append(node);
  return node;
}

for (const [name, label, min, max, step] of fields) {
  const wrapper = element("div", "", el("sliders"), "control");
  element("label", label, wrapper).htmlFor = name;
  const out = element("output", defaults[name], wrapper);
  out.htmlFor = name;
  const input = element("input", "", wrapper);
  Object.assign(input, {id: name, name, type: "range", min, max, step, value: defaults[name]});
  input.addEventListener("input", () => { out.value = input.value; });
}

function metrics(parent, experiments) {
  parent.replaceChildren();
  const row = element("div", "", parent, "payoffs");
  for (const run of experiments) {
    const card = element("div", "", row, "payoff");
    element("span", labels[run.mechanism], card);
    element("strong", ratio(run.copier_to_honest), card);
    element("small", `Honest ${pct(run.honest_mean_dividend)} · Copier ${pct(run.copier_mean_dividend)}`, card);
  }
}

function svg(parent, tag, attrs, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.textContent = text;
  parent.append(node);
  return node;
}

function plot(parent, name, xLabels, series, axis) {
  const node = svg(parent, "svg", {viewBox: "0 0 720 154", class: "chart", role: "img", "aria-label": name});
  svg(node, "text", {x: 47, y: 13}, name);
  const xmax = 703, xmin = 48, ymax = 23, ymin = 118;
  const peak = Math.max(0.1, Math.ceil(Math.max(...series.flatMap(s => s.values)) * 10) / 10);
  const x = i => xmin + (xmax - xmin) * i / Math.max(1, xLabels.length - 1);
  const y = v => ymin - (ymin - ymax) * v / peak;
  for (let i = 0; i <= 2; i++) {
    const v = peak * i / 2;
    svg(node, "line", {x1: xmin, y1: y(v), x2: xmax, y2: y(v), stroke: "#384652"});
    svg(node, "text", {x: xmin - 7, y: y(v) + 4, "text-anchor": "end"}, pct(v));
  }
  for (const s of series) {
    svg(node, "polyline", {points: s.values.map((v, i) => `${x(i)},${y(v)}`).join(" "),
      fill: "none", stroke: s.color, "stroke-width": 2.1, "stroke-dasharray": s.dash || ""});
    if (s.values.length <= 12) s.values.forEach((v, i) => {
      const dot = svg(node, "circle", {cx: x(i), cy: y(v), r: 3.3, fill: s.color});
      svg(dot, "title", {}, `${s.name} at ${axis} ${xLabels[i]}: ${pct(v)}`);
    });
  }
  svg(node, "text", {x: xmin, y: 139}, `${axis} ${xLabels[0]}`);
  svg(node, "text", {x: xmax, y: 139, "text-anchor": "end"}, `${axis} ${xLabels.at(-1)}`);
  const legend = element("div", "", parent, "legend");
  for (const s of series) {
    const item = element("span", "", legend);
    element("b", s.dash ? "┄" : "━", item).style.color = s.color;
    item.append(s.name);
  }
}

function charts(parent, run, minerIds, chain = false) {
  parent.replaceChildren();
  const {rounds} = run;
  const x = rounds.map(r => chain ? r.block : r.tempo);
  const axis = chain ? "Block" : "Tempo";
  plot(parent, "Mean validator dividend", x, [
    {name: "Honest", color: "#a9f28b", values: rounds.map(r => r.honest_mean_dividend)},
    {name: "Copier", color: "#ffaf80", dash: "5 3", values: rounds.map(r => r.copier_mean_dividend)},
  ], axis);
  const colors = ["#9ecaff", "#d0a5ff", "#a9f28b", "#ffaf80", "#ecca79", "#fca9d8"];
  const ids = minerIds.slice(0, colors.length);
  const series = ids.map((id, i) => ({
    name: `Miner ${id}`, color: colors[i], values: rounds.map(r => r.miner_emissions[i]),
  }));
  if (minerIds.length > ids.length) series.push({
    name: "Other miners (combined)", color: "#dce3e9", dash: "5 3",
    values: rounds.map(r => r.miner_emissions.slice(ids.length).reduce((a, b) => a + b, 0)),
  });
  plot(parent, "Miner emission share", x, series, axis);
}

let runs;
function runSimulation() {
  const cfg = Object.fromEntries(fields.map(([name]) => [name, Number(el(name).value)]));
  const values = el("qualities").value.split(",").map(s => s.trim());
  cfg.qualities = values.map(Number);
  if (values.length < 2 || values.length > 64 || !cfg.qualities.some(Boolean) ||
      values.some((s, i) => !s || !Number.isFinite(cfg.qualities[i]) || cfg.qualities[i] < 0 || cfg.qualities[i] > 1)) {
    el("error").textContent = "Enter 2–64 comma-separated numbers from 0 to 1; at least one must be positive.";
    return;
  }
  el("error").textContent = "";
  runs = mechanisms.map(mode => simulate(cfg, mode));
  metrics(el("sim-metrics"), runs);
  renderSimulationChart();
}

function renderSimulationChart() {
  const selected = runs.find(r => r.mechanism === el("mechanism").value);
  charts(el("sim-chart"), selected, selected.rounds[0].miner_emissions.map((_, i) => i + 1));
}

el("configuration").addEventListener("submit", e => { e.preventDefault(); runSimulation(); });
el("mechanism").addEventListener("change", renderSimulationChart);

function showCapture(capture) {
  const {snapshots, validator_roles: roles, miner_uids: miners} = capture;
  el("chain-source").textContent = `NetUID ${capture.netuid} · ${snapshots.length} snapshots · blocks ${snapshots[0].block}–${snapshots.at(-1).block} · ${Object.keys(roles).length} validator rows per block`;
  metrics(el("chain-metrics"), capture.experiments);
  charts(el("chain-chart"), capture.experiments[0], miners, true);
  const table = element("table", "", element("div", "", el("chain-weights"), "table-wrap"));
  const head = element("tr", "", element("thead", "", table));
  for (const label of ["Block", "Validator UID", "Role", ...miners.map(m => `Miner ${m}`)]) {
    element("th", label, head).scope = "col";
  }
  const body = element("tbody", "", table);
  for (const snap of snapshots) {
    for (const [uid, role] of Object.entries(roles)) {
      const row = element("tr", "", body);
      for (const v of [snap.block, uid, role, ...miners.map(m => pct(snap.weights[uid][m]))]) element("td", v, row);
    }
  }
}

let loaded = false;
for (const id of ["sim", "chain"]) {
  el("show-" + id).addEventListener("click", async () => {
    const chain = id === "chain";
    el("show-sim").setAttribute("aria-pressed", !chain);
    el("show-chain").setAttribute("aria-pressed", chain);
    el("chain").hidden = !chain;
    el("simulator").hidden = chain;
    if (!chain || loaded) return;
    el("chain-source").textContent = "Loading recorded localnet data…";
    try {
      const response = await fetch("./fixtures/localnet.json");
      if (!response.ok) throw new Error("capture unavailable");
      showCapture(await response.json());
      loaded = true;
    } catch {
      el("chain-source").textContent = "Could not load the capture. Serve the web folder over HTTP and retry.";
    }
  });
}
runSimulation();
