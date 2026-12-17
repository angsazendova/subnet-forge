const sum = a => a.reduce((x, y) => x + y, 0);
const normalize = a => {
  const total = sum(a);
  return a.map(x => total ? x / total : 0);
};
const column = (matrix, j) => matrix.map(row => row[j]);

export const defaults = {
  qualities: [0.95, 0.78, 0.61, 0.42, 0.30, 0.15],
  honest: 3, copiers: 2, tempos: 24, delay: 2, lag: 1, noise: 0.08, volatility: 0.45, seed: 23,
};

export const mechanisms = ["none", "commit-reveal", "bond-penalty"];

function metrics(honest, copiers) {
  const h = sum(honest) / honest.length, c = sum(copiers) / copiers.length;
  return {honest_mean_dividend: h, copier_mean_dividend: c, copier_to_honest: h ? c / h : null};
}

function epoch(rows, bonds, penalty) {
  const weights = rows.map(normalize), miners = rows[0].length, count = rows.length;
  const caps = Array.from({length: miners}, (_, j) =>
    column(weights, j).sort((a, b) => b - a)[Math.ceil(count / 2) - 1]);
  const clipped = weights.map(row => row.map((w, j) => Math.min(w, caps[j])));
  const incentives = normalize(caps.map((_, j) => sum(column(clipped, j)) / count));
  const byMiner = caps.map((cap, j) => {
    const delta = normalize(column(clipped, j).map(w => w / count));
    return normalize(weights.map((row, i) => {
      const agreement = 1 - Math.min(1, Math.abs(row[j] - cap) / Math.max(cap, row[j], 1e-12));
      const alpha = penalty ? 0.08 + 0.42 * agreement : 0.25;
      const target = penalty ? delta[i] * agreement : delta[i];
      return (1 - alpha) * bonds[i][j] + alpha * target;
    }));
  });
  const nextBonds = weights.map((_, i) => column(byMiner, i));
  return [incentives, normalize(nextBonds.map(row => sum(row.map((b, j) => b * incentives[j])))), nextBonds];
}

export function simulate(cfg, mechanism) {
  if (!mechanisms.includes(mechanism)) throw new Error("Unknown mechanism");
  let state = cfg.seed >>> 0;
  const random = () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 2147483648 - 1;
  };
  const visibility = mechanism === "commit-reveal" ? cfg.delay : 0;
  const warmup = cfg.delay + cfg.lag, miners = cfg.qualities.length;
  const history = [], rounds = [];
  let bonds = Array.from({length: cfg.honest + cfg.copiers}, () => Array(miners).fill(0));
  for (let t = 0; t < cfg.tempos + warmup; t++) {
    const quality = cfg.qualities.map(q => Math.max(0, q + cfg.volatility * random()));
    const honest = Array.from({length: cfg.honest}, () =>
      normalize(quality.map(q => Math.max(0, q + 0.035 * random()))));
    history.push(honest);
    const copiers = Array.from({length: cfg.copiers}, (_, i) => {
      const lag = visibility + (i % 2 ? cfg.lag : 0);
      const source = t >= lag ? history[t - lag][i % cfg.honest] : Array(miners).fill(1 / miners);
      const noise = i % 2 ? cfg.noise : 0;
      return normalize(source.map(w => Math.max(0, w + noise * random())));
    });
    if (t < warmup) continue;
    const [emissions, dividends, nextBonds] = epoch([...honest, ...copiers], bonds, mechanism === "bond-penalty");
    bonds = nextBonds;
    const h = dividends.slice(0, cfg.honest), c = dividends.slice(cfg.honest);
    rounds.push({tempo: rounds.length + 1, miner_emissions: emissions, honest_dividends: h,
      copier_dividends: c, ...metrics(h, c)});
  }
  return {mechanism, rounds, ...metrics(
    rounds.flatMap(r => r.honest_dividends), rounds.flatMap(r => r.copier_dividends))};
}
