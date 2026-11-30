import io
import json

import pytest

from kiros import models
from kiros.cli import main
from kiros.provider import KirosError

FREE = ("particle-ai/particle-1:free", "baidu/ernie-5.5-flash-preview:free")
NEMOTRON = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEEPSEEK = "deepseek/deepseek-v4.1-flash"


def entry(model, prompt="0", completion="0", tools=True, context=1000):
    return {
        "id": model,
        "pricing": {"prompt": prompt, "completion": completion},
        "supported_parameters": ["tools"] if tools else ["temperature"],
        "context_length": context,
    }


def healthy():
    return [
        *(entry(m) for m in FREE),
        entry(NEMOTRON, tools=False),
        entry(DEEPSEEK, "0.00000004", "0.00000019"),
    ]


def test_healthy_catalog_has_no_problems():
    report = models.compare(healthy())
    assert report.problems == [] and report.notes == []
    assert sorted(report.ok) == sorted([*FREE, NEMOTRON, DEEPSEEK])


def test_each_drift_is_named():
    catalog = [
        entry(FREE[0], "0.000001", "0"),  # no longer free
        entry(NEMOTRON, tools=True),  # newly tool-capable
        entry(DEEPSEEK, "0.000000051", "0.000000567", tools=False),  # dearer, no tools
    ]  # FREE[1] missing
    report = models.compare(catalog)
    keys = {(key, values["model"]) for key, values in report.problems}
    assert keys == {
        ("sync.not_free", FREE[0]),
        ("sync.missing", FREE[1]),
        ("sync.over_ceiling", DEEPSEEK),
        ("sync.tools_lost", DEEPSEEK),
    }
    over = dict(report.problems)["sync.over_ceiling"]
    assert (over["prompt"], over["completion"]) == ("0.051", "0.567")
    assert report.notes == [("sync.tools_new", {"model": NEMOTRON})]
    assert report.ok == [NEMOTRON]


def test_candidates_are_free_tool_models_only_bounded_and_escaped():
    catalog = healthy() + [
        entry("a/big:free", context=9000),
        entry("b/paid:free", prompt="0.1"),
        entry("c/notools:free", tools=False),
        entry("d/plain", context=99999),
        entry("e/\x1b[31mred:free", context=10),
        *(entry(f"z/m{i}:free", context=5) for i in range(20)),
    ]
    candidates = models.compare(catalog).candidates
    assert candidates[0] == ("a/big:free", 9000)
    assert candidates[1] == ("e/\\u001b[31mred:free", 10)
    names = [name for name, _ in candidates]
    assert len(names) == models.MAX_CANDIDATES
    assert not {"b/paid:free", "c/notools:free", "d/plain"} & set(names)


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_is_bounded_and_sends_no_key():
    seen = {}

    def opener(request, timeout):
        seen["headers"] = dict(request.header_items())
        seen["timeout"] = timeout
        return Response(json.dumps({"data": healthy() + [1, {"id": 2}]}).encode())

    assert [item["id"] for item in models.fetch_catalog(opener)] == [*FREE, NEMOTRON, DEEPSEEK]
    assert "Authorization" not in seen["headers"] and seen["timeout"] == models.TIMEOUT

    with pytest.raises(KirosError) as big:
        models.fetch_catalog(lambda r, timeout: Response(b" " * (models.MAX_CATALOG_BYTES + 1)))
    assert big.value.key == "sync.invalid"
    for body in (b"not json", b"[]", b'{"data": {}}'):
        with pytest.raises(KirosError) as bad:
            models.fetch_catalog(lambda r, timeout, body=body: Response(body))
        assert bad.value.key == "sync.invalid"

    def offline(request, timeout):
        raise OSError("down")

    with pytest.raises(KirosError) as down:
        models.fetch_catalog(offline)
    assert down.value.key == "sync.unreachable"


def test_cli_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(models, "fetch_catalog", lambda: healthy())
    assert main(["models", "sync"]) == 0
    out = capsys.readouterr().out
    assert "ok: " + DEEPSEEK in out and "Übernommen wird nichts" in out

    monkeypatch.setattr(models, "fetch_catalog", lambda: healthy()[1:])
    assert main(["--lang", "en", "models", "sync"]) == 1
    assert "MISSING: " + FREE[0] in capsys.readouterr().out

    def down():
        raise KirosError("sync.unreachable")

    monkeypatch.setattr(models, "fetch_catalog", down)
    assert main(["models", "sync"]) == 2
    assert "nicht erreichbar" in capsys.readouterr().err
