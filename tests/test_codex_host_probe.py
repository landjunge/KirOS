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
        (lambda r: r["turn_start_sent"].update({"probe-extra": 1}), "turn/start count"),
        (lambda r: r["turn_start_sent"].update({"probe-a": True}), "turn/start count"),
        (lambda r: r.update({"turn_start_sent_total": 4.0}), "turn/start count total"),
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


@pytest.fixture(scope="module")
def good_independent(tmp_path_factory):
    import asyncio

    base = tmp_path_factory.mktemp("probe-independent")
    counts = base / "turns.json"
    report = asyncio.run(probe.run(launcher(base, "probe"), base / "run", "kiros#7", counts))
    return report, counts


def test_independent_count_is_reconciled_with_the_probe(good_independent):
    report, path = good_independent
    assert probe.check(report) == [], report
    assert report["independent_turn_starts"] == probe.EXPECTED_TURN_STARTS
    assert report["independent_turn_starts_total"] == 4
    assert json.loads(path.read_text())["turn_starts"] == 4
    assert "server's own count" in report["evidence_scope"]


def test_without_a_count_file_the_scope_is_explicit(good):
    assert "independent_turn_starts" not in good
    assert "no independent count" in good["evidence_scope"]


async def test_an_absent_count_file_fails(tmp_path):
    report = await probe.run(
        launcher(tmp_path, "probe"), tmp_path / "run", "kiros#7", tmp_path / "missing.json"
    )
    assert report["independent_turn_starts"] is None
    assert any("absent or unreadable" in t for t in probe.check(report))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda r: r["independent_turn_starts"].update({"probe-a": 2}), "independent turn/start"),
        (lambda r: r["independent_turn_starts"].update({"probe-e": 1}), "independent turn/start"),
        (lambda r: r.update({"independent_turn_starts": None}), "absent or unreadable"),
        (
            lambda r: r["turn_start_sent"].update({"probe-b": 2}),
            "differs from the probe's own count",
        ),
    ],
)
def test_mismatched_independent_counts_fail(good_independent, change, expected):
    report = copy.deepcopy(good_independent[0])
    assert probe.check(report) == []
    change(report)
    assert any(expected in t for t in probe.check(report)), probe.check(report)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda data: data["by_client"].update({"probe-extra": 1}), "probe-extra"),
        (lambda data: data["by_client"].update({"probe-extra": 0}), "probe-extra"),
        (lambda data: data["by_client"].update({"null": 1}), "'null'"),
        (lambda data: data["by_client"].update({"probe-a": True}), "integer counts"),
        (lambda data: data["by_client"].update({"probe-a": 1.0}), "integer counts"),
        (lambda data: data["by_client"].update({"probe-e": False}), "integer counts"),
        (lambda data: data["by_client"].pop("probe-b"), "integer counts"),
        (lambda data: data.update({"turn_starts": 5}), "count total 5"),
        (lambda data: data.update({"turn_starts": 4.0}), "count total 4.0"),
        (lambda data: data.pop("turn_starts"), "count total None"),
    ],
)
def test_server_count_file_cannot_hide_extra_ids_or_wrong_number_types(
    tmp_path, good_independent, change, expected
):
    original, source = good_independent
    data = json.loads(source.read_text())
    change(data)
    path = tmp_path / "turns.json"
    path.write_text(json.dumps(data))
    independent = probe.read_independent(path)
    report = dict(
        original,
        independent_turn_starts=independent["by_client"],
        independent_turn_starts_total=independent["turn_starts"],
    )
    assert any(expected in problem for problem in probe.check(report)), probe.check(report)


def test_server_count_file_with_duplicate_ids_is_unreadable(tmp_path):
    path = tmp_path / "turns.json"
    path.write_text('{"turn_starts": 4, "by_client": {"probe-a": 2, "probe-a": 1}}')
    assert probe.read_independent(path) is None


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda r: r["final_state"]["probe-a"].update({"session": "kiros#8"}), "ledger session"),
        (lambda r: r["final_state"]["probe-b"].update({"task_id": "probe-x"}), "ledger task"),
        (lambda r: r["final_state"]["probe-c"].update({"thread_id": "thread-9"}), "ledger thread"),
        (
            lambda r: r["final_state"]["probe-d"].update({"generation": "other"}),
            "ledger generation",
        ),
        (lambda r: r["generation_1"].update({"thread": None}), "thread ids not reported"),
        (lambda r: r["final_state"]["probe-a"].update({"answer": "other"}), "ledger turn, answer"),
        (
            lambda r: r["final_state"]["probe-e"].update({"task_id": "probe-e"}),
            "ledger record exists",
        ),
    ],
)
def test_wrong_task_session_or_thread_fails(good, change, expected):
    broken = copy.deepcopy(good)
    change(broken)
    assert any(expected in text for text in probe.check(broken)), probe.check(broken)
