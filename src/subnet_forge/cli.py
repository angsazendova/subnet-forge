"""Subnet Forge command line."""

import argparse
import csv
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .model import Config, simulate
from .replay import replay

MECHANISMS = ("none", "commit-reveal", "bond-penalty")


def write_report(report, json_path, csv_path):
    if json_path:
        json_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if csv_path:
        with csv_path.open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["mechanism", "tempo", "role", "index", "reward_share"])
            for experiment in report["experiments"]:
                for row in experiment["rounds"]:
                    for role, key in (("miner", "miner_emissions"),
                                      ("honest", "honest_dividends"),
                                      ("copier", "copier_dividends")):
                        for idx, value in enumerate(row[key]):
                            writer.writerow([experiment["mechanism"], row["tempo"], role, idx, value])
    print(f'{"Mechanism":<20} {"Honest mean":>12} {"Copier mean":>12} {"Copier / honest":>16}')
    for x in report["experiments"]:
        ratio = x["copier_to_honest"]
        ratio_text = f"{ratio:.3f}x" if ratio is not None else "n/a"
        print(f'{x["mechanism"]:<20} {x["honest_mean_dividend"]:>12.2%}'
              f' {x["copier_mean_dividend"]:>12.2%} {ratio_text:>16}')


def main(argv=None):
    parser = argparse.ArgumentParser(prog="subnet-forge", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    bench = commands.add_parser("benchmark", aliases=["simulate"], help="run an offline experiment")
    bench.add_argument("--mechanism", choices=(*MECHANISMS, "all"), default="all")
    bench.add_argument("--qualities", help="comma-separated miner qualities (0–1)")
    for name in ("honest", "copiers", "tempos", "delay", "lag", "seed"):
        bench.add_argument(f"--{name}", type=int, default=getattr(Config(), name))
    for name in ("noise", "volatility"):
        bench.add_argument(f"--{name}", type=float, default=getattr(Config(), name))
    replay_cmd = commands.add_parser("replay", help="replay an immutable localnet capture")
    replay_cmd.add_argument("capture", type=Path)
    chain = commands.add_parser("localnet", help="seed a fresh isolated localnet and capture weights")
    chain.add_argument("--port", type=int, default=19944, help="loopback RPC port")
    for cmd in (bench, replay_cmd, chain):
        cmd.add_argument("--json", type=Path, help="write machine-readable report")
        cmd.add_argument("--csv", type=Path, help="write per-participant reward shares")
    args = parser.parse_args(argv)
    try:
        if args.csv:
            csv_output = args.csv.resolve()
            if args.command == "replay" and csv_output == args.capture.resolve():
                raise ValueError("--csv must not overwrite the replay capture")
            if args.json and csv_output == args.json.resolve():
                raise ValueError("--csv and --json must use different paths")
        if args.command in ("simulate", "benchmark"):
            config = Config(**{
                k: (tuple(map(float, args.qualities.split(","))) if args.qualities else Config().qualities)
                if k == "qualities" else getattr(args, k)
                for k in Config.__dataclass_fields__
            })
            modes = MECHANISMS if args.mechanism == "all" else [args.mechanism]
            report = {"schema_version": 1, "source": "simulation", "config": asdict(config),
                      "experiments": [simulate(config, mode) for mode in modes]}
        elif args.command == "replay":
            report = replay(json.loads(args.capture.read_text()))
        else:
            from .localnet import capture

            report = replay(capture(args.port))
        write_report(report, args.json, args.csv)
    except (ValueError, OSError, KeyError, RuntimeError, ImportError) as exc:
        print(f"subnet-forge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
