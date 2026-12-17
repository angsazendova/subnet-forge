# Subnet Forge

**Measure whether copying validator weights pays before changing your Bittensor subnet's incentives.** Subnet Forge compares three policies in a seeded experiment and replays reward accounting on real weights from an isolated local Subtensor chain.

[Watch the narrated demo and pitch (2:23)](https://angsazendova.github.io/subnet-forge/demo.mp4), or open [the local video](web/demo.mp4).

## Quick start

Requires Python 3.10+ for the CLI. The standalone simulation has no runtime dependencies, wallet, or RPC connection.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e .
subnet-forge benchmark --json benchmark.json --csv benchmark.csv
subnet-forge benchmark --qualities .95,.70,.42,.25 --honest 4 --copiers 2 \
  --tempos 48 --delay 4 --lag 2 --noise .10 --seed 42
subnet-forge simulate --mechanism commit-reveal
subnet-forge replay web/fixtures/localnet.json
python -m http.server 8765 --bind 127.0.0.1 --directory web
```

Open <http://127.0.0.1:8765>. The dashboard is plain HTML, CSS and JavaScript with no build step, remote assets or backend. In GitHub repository settings, set **Pages → Source → GitHub Actions**; `checks.yml` publishes `web/` after tests on pushes to `main`. Select **Localnet capture** to inspect recorded weights, replay scores and download the fixture.

## What is measured

| Mechanism | Modeled behavior |
| --- | --- |
| None | Exact copiers reuse a current honest vector; alternating copiers also apply extra configurable lag and noise. |
| Commit-reveal | Copiers can only use honest vectors with a configurable N-tempo publication delay. Honest rows are modeled in scoring order; this does not simulate encryption, liveness or actual block/epoch timing. |
| Bond penalty | A liquid-alpha-inspired experiment: agreement with the clipped consensus cap determines each EMA update rate and attenuates its new bond contribution. This is not the Subtensor liquid-alpha formula. |

The **copier-to-honest ratio** is the mean modeled dividend share per copying validator divided by the mean per honest validator. Below 1× means a copier earned less on average; it is not a profitability claim because evaluation cost, actual token emissions, and price are out of scope. Shares are normalized independently for the miner and validator pools. Default seed 23:

| Scenario | Honest mean | Copier mean | Copier / honest |
| --- | ---: | ---: | ---: |
| No defense | 20.91% | 18.64% | 0.891× |
| Two-tempo reveal delay | 21.78% | 17.33% | 0.796× |
| Bond penalty | 21.81% | 17.28% | 0.792× |

These are scenario results, not universal guarantees. All mechanisms use the same seeded observations and fixed prehistory, so changing reveal delay does not affect the other two baselines. Longer delay does not always reduce copier rewards. Low volatility can make stale weights still useful; coincidentally similar rows are not proof of copying. Vary lag, noise, validator composition and miner volatility before drawing conclusions.

## Fresh local Subtensor capture

Requires Docker and `pip install -e '.[chain]'`. This procedure is **only for a disposable localnet**. The runner accepts a loopback port, not an endpoint, and refuses to sign against any genesis except the pinned development chain or to seed an occupied NetUID 2.

```sh
docker run --detach --rm --name subnet-forge-localnet \
  --publish 127.0.0.1:19944:9944 \
  ghcr.io/opentensor/subtensor-localnet@sha256:0245f346bbfa60a594a9e550493e70bb8583f134834ed9837491487e3fff5382
# Wait until curl -fsS http://127.0.0.1:19944/health shows the node is ready.
subnet-forge localnet --json localnet-run.json --csv localnet-run.csv
subnet-forge replay localnet-run.json
docker stop subnet-forge-localnet
```

The runner registers NetUID 2 and six participants using the node's funded development account and fresh in-memory, test-only hotkeys. It stakes and funds three validators with genesis tokens, submits nine predetermined test vectors across three rounds, then pins a metagraph and weight query to each recorded block. The copier uses the exact first honest row at round 1 and its previous-round row thereafter. The image's original commit-reveal setting is disabled **only in this test subnet** so the fixture records revealed vectors without depending on a production drand beacon. Replay runs the baseline and hypothetical bond penalty over unchanged observations at equal modeled stake; it does not reconstruct a counterfactual commit-reveal strategy from data not captured. The committed fixture records a baseline ratio of **0.885×** and a bond-penalty replay ratio of **0.860×**.

**SDK compatibility:** SDK 11.3.14's `subnets.all()` expects the later `SubtensorModule.DissolveCleanupQueue` storage entry, absent in runtime spec 425. Use known NetUID 2, `NetworksAdded` for existence, and block-pinned `subnets.metagraph(netuid, block=..., commitments=False)` and `weights.weights(netuid, block=...)` for reads. `chain_getBlockHash(0)` checks genesis even when block 0 state was pruned. Capped `register_limit` calls use the SDK's prepared-signature API for the legacy development runtime, with a second genesis check before signing. No wallet files, seeds, or key material are written by the runner.

## Architecture and tests

- `src/subnet_forge/model.py`: seeded quality and validator vectors; stake-weighted median clipping, emission normalization, exponential bond updates and validator dividends.
- `src/subnet_forge/localnet.py` / `replay.py`: isolated chain seeding and observation; replay uses the same accounting, treating role labels as benchmark ground truth, not inference.
- `web/engine.mjs` / `web/app.mjs`: equivalent browser simulation and static viewer for `web/fixtures/localnet.json`. The fixture is a generated observation, not simulated or manually edited data.
- `pip install -e '.[test]'` then `pytest -q`; Node 22 enables Python/JS parity tests. The live Docker integration is an explicit manual check.

## Pitch

Subnet teams risk paying validators for imitation rather than independently measuring the commodity. Today, even asking whether a configuration rewards imitation can mean writing a custom network harness. **Subnet Forge makes incentive changes testable:** run the same seeded scenario on a laptop, share it with reviewers, and attach actual chain observations when needed. Start with subnet maintainers and validator operators via an MIT-licensed quickstart and reproducible examples. Next, package JSON policies for CI regression checks and validate with early teams by tracking time to reproduce results and adoption of incentive checks in PRs.

**Pre-existing work disclosure:** All Subnet Forge project code and assets were built for this hackathon. The upstream Bittensor SDK and Localnet image are third-party dependencies, not original project code. MIT licensed.
