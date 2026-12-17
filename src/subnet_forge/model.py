"""Deterministic, deliberately simplified Yuma-style accounting."""

from dataclasses import dataclass
from math import isfinite

MAX_LOOKBACK = 128


@dataclass(frozen=True)
class Config:
    qualities: tuple[float, ...] = (0.95, 0.78, 0.61, 0.42, 0.30, 0.15)
    honest: int = 3
    copiers: int = 2
    tempos: int = 24
    delay: int = 2
    lag: int = 1
    noise: float = 0.08
    volatility: float = 0.45
    seed: int = 23

    def __post_init__(self):
        if not 2 <= len(self.qualities) <= 64 or any(
            not isfinite(q) or not 0 <= q <= 1 for q in self.qualities
        ) or not any(self.qualities):
            raise ValueError("provide 2–64 qualities in [0, 1], at least one positive")
        if not (1 <= self.honest <= 32 and 1 <= self.copiers <= 32):
            raise ValueError("honest validators and copiers must each be in 1–32")
        if not (1 <= self.tempos <= 512 and 1 <= self.delay <= 64 and 0 <= self.lag <= 64):
            raise ValueError("tempos must be in 1–512, delay in 1–64, and lag in 0–64")
        if not (0 <= self.noise <= 1 and 0 <= self.volatility <= 1):
            raise ValueError("noise and volatility must be in [0, 1]")


class Random:
    def __init__(self, seed):
        self.state = seed & 0xFFFFFFFF

    def signed(self):
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return self.state / 2147483648 - 1


def normalize(values):
    total = sum(values)
    return [v / total if total else 0.0 for v in values]


def epoch(rows, stakes, bonds, *, bond_penalty=False):
    if not rows or not rows[0] or len(stakes) != len(rows) or not any(stakes):
        raise ValueError("weights require a nonempty matrix and positive total stake")
    weights = [normalize(row) for row in rows]
    stakes = normalize(stakes)
    miners = len(weights[0])
    validators = len(stakes)
    caps = []
    for j in range(miners):
        cumulative = 0.0
        cap = 0.0
        for i in sorted(range(validators), key=lambda i: weights[i][j], reverse=True):
            cumulative += stakes[i]
            if cumulative + 1e-12 >= 0.5:
                cap = weights[i][j]
                break
        caps.append(cap)
    clipped = [[min(w, cap) for w, cap in zip(row, caps)] for row in weights]
    incentives = normalize([
        sum(stakes[i] * clipped[i][j] for i in range(validators))
        for j in range(miners)
    ])
    new_bonds = [[0.0] * miners for _ in stakes]
    for j, cap in enumerate(caps):
        delta = normalize([stakes[i] * clipped[i][j] for i in range(validators)])
        blended = []
        for i in range(validators):
            agreement = 1.0 - min(1.0, abs(weights[i][j] - cap) / max(cap, weights[i][j], 1e-12))
            alpha = 0.08 + 0.42 * agreement if bond_penalty else 0.25
            target = delta[i] * agreement if bond_penalty else delta[i]
            blended.append((1 - alpha) * bonds[i][j] + alpha * target)
        for i, value in enumerate(normalize(blended)):
            new_bonds[i][j] = value
    dividends = normalize([
        sum(bond * incentive for bond, incentive in zip(row, incentives))
        for row in new_bonds
    ])
    return incentives, dividends, new_bonds


def reward_metrics(honest, copiers):
    return {
        "honest_mean_dividend": sum(honest) / len(honest),
        "copier_mean_dividend": sum(copiers) / len(copiers),
        "copier_to_honest": (
            (sum(copiers) / len(copiers)) / (sum(honest) / len(honest))
            if sum(honest) else None
        ),
    }


def simulate(cfg, mechanism):
    if mechanism not in {"none", "commit-reveal", "bond-penalty"}:
        raise ValueError("unknown mechanism")
    rng = Random(cfg.seed)
    visibility = cfg.delay if mechanism == "commit-reveal" else 0
    history, rounds = [], []
    miners = len(cfg.qualities)
    size = cfg.honest + cfg.copiers
    bonds = [[0.0] * miners for _ in range(size)]
    warmup = MAX_LOOKBACK
    for t in range(cfg.tempos + warmup):
        quality = [max(0, q + cfg.volatility * rng.signed()) for q in cfg.qualities]
        honest = [normalize([max(0, q + 0.035 * rng.signed()) for q in quality])
                  for _ in range(cfg.honest)]
        history.append(honest)
        copiers = []
        for i in range(cfg.copiers):
            lag = visibility + (cfg.lag if i % 2 else 0)
            source = history[t - lag][i % cfg.honest] if t >= lag else [1 / miners] * miners
            noise = cfg.noise if i % 2 else 0.0
            copiers.append(normalize([max(0, w + noise * rng.signed()) for w in source]))
        if t < warmup:
            continue
        emission, dividend, bonds = epoch(
            honest + copiers, [1.0] * size, bonds, bond_penalty=mechanism == "bond-penalty"
        )
        rounds.append({
            "tempo": len(rounds) + 1,
            "miner_emissions": emission,
            "honest_dividends": dividend[:cfg.honest],
            "copier_dividends": dividend[cfg.honest:],
            **reward_metrics(dividend[:cfg.honest], dividend[cfg.honest:]),
        })
    return {
        "mechanism": mechanism,
        "rounds": rounds,
        **reward_metrics(
            [v for row in rounds for v in row["honest_dividends"]],
            [v for row in rounds for v in row["copier_dividends"]],
        ),
    }
