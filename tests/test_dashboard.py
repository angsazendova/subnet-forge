import json
import shutil
import subprocess
from pathlib import Path

import pytest

from subnet_forge.model import Config, simulate

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is needed for browser engine parity")
@pytest.mark.parametrize("settings", [{}, {"seed": 42, "delay": 7, "honest": 4, "copiers": 4}])
def test_browser_engine_matches_cli(settings):
    data = subprocess.check_output([
        "node", "--input-type=module", "-e",
        'import {defaults, mechanisms, simulate} from "./web/engine.mjs";'
        'const cfg = {...defaults, ...JSON.parse(process.argv[1])};'
        'console.log(JSON.stringify(mechanisms.map(m => simulate(cfg, m))));',
        json.dumps(settings),
    ], cwd=ROOT, text=True)
    browser = json.loads(data)
    for js in browser:
        python = simulate(Config(**settings), js["mechanism"])
        assert js["copier_to_honest"] == pytest.approx(python["copier_to_honest"], abs=1e-12)
        for j, p in zip(js["rounds"], python["rounds"], strict=True):
            for key in ("miner_emissions", "honest_dividends", "copier_dividends"):
                assert j[key] == pytest.approx(p[key], abs=1e-12)
