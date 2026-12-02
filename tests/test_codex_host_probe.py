"""The isolated probe must fail on missing proof, never print a hopeful report (fake app-server)."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FAKE = Path(__file__).with_name("fake_codex_app_server.py")


def load_probe():
    spec = importlib.util.spec_from_file_location(
        "codex_host_probe", ROOT / "scripts/codex_host_probe.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load_probe()


def launcher(tmp_path, mode):
    path = tmp_path / f"codex-{mode}"
    path.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@" '
        f'--state "{tmp_path / "turns.json"}" --mode "{mode}"\n'
    )
    path.chmod(0o700)
    return str(path)


async def test_the_normal_path_is_proved_and_exits_with_zero(tmp_path, capsys):
    report = await probe.run(launcher(tmp_path, "probe"), tmp_path / "run", "kiros#7")
    assert probe.check(report) == [], report
    assert report["turn_start_sent"] == probe.EXPECTED_TURN_STARTS
    assert report["closed_cleanly"] is True
    assert report["final_state"]["probe-d"]["state"] == "unknown"
    assert report["final_state"]["probe-e"]["state"] is None


def test_main_prints_the_report_and_exits_with_zero(tmp_path, capsys):
    code = probe.main([launcher(tmp_path, "probe"), str(tmp_path / "run"), "kiros#7"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True and out["problems"] == []


def test_a_missing_final_answer_makes_the_probe_fail(tmp_path, capsys):
    code = probe.main([launcher(tmp_path, "probe-no-final"), str(tmp_path / "run"), "kiros#7"])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["ok"] is False
    assert any(text.startswith("A done: state") for text in out["problems"])
    assert any(text.startswith("final state of probe-a") for text in out["problems"])


def test_a_wrong_usage_is_not_a_success(capsys):
    assert probe.main(["only-one-argument"]) == 2


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    import asyncio

    base = tmp_path_factory.mktemp("probe-good")
    return asyncio.run(probe.run(launcher(base, "probe"), base / "run", "kiros#7"))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda r: r["turn_start_sent"].update({"probe-a": 2}), "turn/start count"),
        (lambda r: r["turn_start_sent"].update({"probe-e": 1}), "turn/start count"),
        (lambda r: r.update({"closed_cleanly": False}), "read to its end"),
        (lambda r: r["cases"].pop("D_abort_before_end"), "D_abort_before_end: no evidence"),
        (
            lambda r: r["cases"]["C_lost_start_answer"].update({"note": "answer arrived in time"}),
            "C: the lost",
        ),
        (
            lambda r: r["cases"]["A_end_then_duplicate"]["done"].update({"answer": ""}),
            "A done: no answer",
        ),
        (
            lambda r: r["cases"]["B_duplicate_during_turn"]["during"].update({"turn_id": "other"}),
            "B: the duplicate",
        ),
        (
            lambda r: r["cases"]["E_second_task_while_busy"].update({"record_created": True}),
            "E: a record",
        ),
        (
            lambda r: r["final_state"]["probe-b"].update({"state": "unknown"}),
            "final state of probe-b",
        ),
        (lambda r: r.pop("final_state"), "final_state: no evidence"),
        (lambda r: r.update({"error": "TimeoutError: x"}), "run aborted"),
        (
            lambda r: r["generation_2"].update({"generation": r["generation_1"]["generation"]}),
            "new generation",
        ),
    ],
)
def test_check_names_every_missing_or_wrong_proof(good, change, expected):
    assert probe.check(good) == [], good
    broken = copy.deepcopy(good)
    change(broken)
    assert any(expected in text for text in probe.check(broken)), probe.check(broken)
