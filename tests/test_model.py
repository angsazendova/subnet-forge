import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from subnet_forge.cli import main
from subnet_forge.model import Config, epoch, simulate
from subnet_forge.replay import replay


def test_epoch_clips_outlier_and_normalizes_rewards():
    emission, dividends, bonds = epoch([[1, 0], [1, 0], [0, 1]], [1, 1, 1], [[0, 0]] * 3)
    assert emission == [1, 0]
    assert dividends == [0.5, 0.5, 0]
    assert bonds == [[0.5, 0], [0.5, 0], [0, 0]]


def test_stale_copying_and_bond_penalty_measured():
    cfg = Config()
    base = simulate(cfg, "none")
    delayed = simulate(cfg, "commit-reveal")
    penalty = simulate(cfg, "bond-penalty")
    assert base == simulate(cfg, "none")
    assert len(base["rounds"]) == cfg.tempos
    assert 0 < delayed["copier_to_honest"] < base["copier_to_honest"]
    assert 0 < penalty["copier_to_honest"] < base["copier_to_honest"]


def test_reveal_delay_does_not_change_other_mechanisms():
    cfg = Config()
    delayed = replace(cfg, delay=6)
    for mode in ("none", "bond-penalty"):
        assert simulate(cfg, mode) == simulate(delayed, mode)
    assert simulate(cfg, "commit-reveal") != simulate(delayed, "commit-reveal")


def test_invalid_config():
    with pytest.raises(ValueError, match="qualities"):
        Config(qualities=(0.0, 0.0))


def test_cli_exports(tmp_path):
    raw, table = tmp_path / "out.json", tmp_path / "out.csv"
    assert main(["benchmark", "--tempos", "3", "--json", str(raw), "--csv", str(table)]) == 0
    report = json.loads(raw.read_text())
    assert [r["mechanism"] for r in report["experiments"]] == ["none", "commit-reveal", "bond-penalty"]
    with table.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 * 3 * 11


def test_cli_rejects_csv_alias_of_capture(tmp_path, capsys):
    capture = tmp_path / "capture.json"
    original = b"unchanged"
    capture.write_bytes(original)
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    assert main(["replay", str(capture), "--csv", str(subdir / ".." / capture.name)]) == 1
    assert "--csv must not overwrite the replay capture" in capsys.readouterr().err
    assert capture.read_bytes() == original


def test_cli_rejects_csv_alias_of_json_output(tmp_path, capsys):
    output = tmp_path / "report.json"
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    assert main(["benchmark", "--json", str(output),
                 "--csv", str(subdir / ".." / output.name)]) == 1
    assert "--csv and --json must use different paths" in capsys.readouterr().err
    assert not output.exists()


def test_replay_known_rows():
    report = replay({
        "miner_uids": [1, 2],
        "validator_roles": {"3": "honest", "4": "honest", "5": "copier"},
        "snapshots": [{"block": 333, "weights": {"3": {"1": 1}, "4": {"1": 1}, "5": {"2": 1}}}],
    })
    assert report["experiments"][0]["rounds"][0]["block"] == 333
    assert report["experiments"][0]["copier_to_honest"] == 0


def assert_replay_values(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key, value in expected.items():
            assert_replay_values(actual[key], value)
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for item, value in zip(actual, expected):
            assert_replay_values(item, value)
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12)
    else:
        assert actual == expected


def test_committed_localnet_capture_replays_nonempty_observations():
    path = Path(__file__).resolve().parents[1] / "web/fixtures/localnet.json"
    capture = json.loads(path.read_text())
    snapshots = capture["snapshots"]
    assert len(snapshots) == 3
    assert sorted({s["block"] for s in snapshots}) == [s["block"] for s in snapshots]
    assert all(len(s["weights"]) == 3 and len(s["metagraph"]["neuron_uids"]) == 6 for s in snapshots)
    honest, _, copier = capture["validator_roles"]
    assert snapshots[0]["weights"][copier] == snapshots[0]["weights"][honest]
    assert snapshots[1]["weights"][copier] == snapshots[0]["weights"][honest]
    assert snapshots[2]["weights"][copier] == snapshots[1]["weights"][honest]
    assert_replay_values(replay(capture)["experiments"], capture["experiments"])
