"""Run the same reward accounting over observed validator weights."""

from math import isfinite

from .model import epoch, reward_metrics


def replay(capture):
    miners = capture["miner_uids"]
    validators = capture["validator_roles"]
    snapshots = capture["snapshots"]
    roles = list(validators.values())
    if (not miners or not snapshots or set(roles) != {"honest", "copier"}
            or len(set(miners)) != len(miners)):
        raise ValueError("capture needs unique miners, both validator roles, and snapshots")
    experiments = []
    for mode in ("none", "bond-penalty"):
        rounds = []
        bonds = [[0.0] * len(miners) for _ in validators]
        for i, snapshot in enumerate(snapshots, 1):
            weights = snapshot["weights"]
            rows = [[weights[uid].get(str(m), 0.0) for m in miners] for uid in validators]
            if any(not any(row) or any(not isfinite(w) or w < 0 for w in row) for row in rows):
                raise ValueError("every labeled validator needs a nonzero valid weight row")
            emission, dividends, bonds = epoch(
                rows, [1.0] * len(rows), bonds, bond_penalty=mode == "bond-penalty"
            )
            honest = [v for v, role in zip(dividends, roles) if role == "honest"]
            copiers = [v for v, role in zip(dividends, roles) if role == "copier"]
            rounds.append({"tempo": i, "block": snapshot["block"], "miner_emissions": emission,
                           "honest_dividends": honest, "copier_dividends": copiers,
                           **reward_metrics(honest, copiers)})
        experiments.append({
            "mechanism": mode,
            "rounds": rounds,
            **reward_metrics([v for r in rounds for v in r["honest_dividends"]],
                             [v for r in rounds for v in r["copier_dividends"]]),
        })
    return {**capture, "schema_version": 1, "source": "localnet-replay", "experiments": experiments}
