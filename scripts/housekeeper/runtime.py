"""Owner-operated KirOS role. Inputs are never shell commands."""

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from hashlib import sha256
from pathlib import Path

ROOT = Path.home() / ".local/state/kiros/housekeeper"
KINDS = ["local", "cli", "vault", "cloud"]
RULES = {
    "TollGate": "Prüfe den Preisvergleich und nenne eine nächste Prüfung. Keine Änderung.",
    "ThreadDesk": "Fasse die angegebenen offenen Aufgaben zusammen. Keine Änderung.",
    "KirOS": "Prüfe den angegebenen Betriebsstatus und nenne ein Risiko. Keine Änderung.",
}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def store(path, x):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as t:
        json.dump(x, t, ensure_ascii=False)
        t.flush()
        os.fsync(t.fileno())
    os.replace(t.name, path)


def tag(raw):
    return sha256(raw).hexdigest()


def local(p, question=None):
    url = "http://127.0.0.1:" + str(p["port"]) + "/api/"

    class Direct(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a):
            return None

    def call(route, body=None):
        with urllib.request.build_opener(Direct, urllib.request.ProxyHandler({})).open(
            urllib.request.Request(
                url + route,
                data=None if body is None else json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            ),
            timeout=360,
        ) as r:
            return json.loads(r.read(2**20))

    m = p["model"]
    tags = call("tags")["models"]
    require(any(t.get("name") == m and not t.get("remote_model") for t in tags), "model_absent")
    meta = call("show", {"model": m})
    require(
        not meta.get("remote_host")
        and not meta.get("remote_model")
        and "completion" in meta.get("capabilities", []),
        "local_only",
    )
    if p["kind"] == "cli":
        exe = shutil.which("ollama")
        require(exe, "cli_missing")
    if not question:
        return {"available": True, "billing": "local"}
    if p["kind"] == "cli":
        env = {
            "HOME": str(Path.home()),
            "OLLAMA_NO_CLOUD": "1",
            "OLLAMA_HOST": url.split("/api")[0],
        }
        text = subprocess.run(
            [exe, "run", m, question],
            env=env,
            capture_output=True,
            timeout=360,
            check=True,
            text=True,
        ).stdout.strip()
    else:
        text = call(
            "generate",
            {
                "model": m,
                "prompt": question,
                "stream": False,
                "keep_alive": 0,
                "options": {"num_predict": 32, "num_thread": 2},
            },
        )["response"].strip()
    require(text and len(text) <= 2048, "invalid_answer")
    return {"answer": text, "billing": "local", "api_usd": 0}


def connector(p, question=None, job=None):
    path = Path(p["adapter"])
    require(
        path.is_absolute()
        and path.is_file()
        and not path.is_symlink()
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o022
        and tag(path.read_bytes()) == p["pin"],
        "adapter_changed",
    )

    def invoke(action):
        payload = dict(action=action, profile=p, job=job)
        if action == "run":
            payload["prompt"] = question
        res = subprocess.run(
            [str(path)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=210,
            check=True,
            env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
        )
        return json.loads(res.stdout)

    cap = invoke("probe")
    require(
        cap.get("available") is True
        and cap.get("model") == p["model"]
        and cap.get("billing") == p["billing"]
        and cap.get("scope") == "read-only",
        "capability_missing",
    )
    if p["billing"] == "quota":
        require(
            cap.get("quota_remaining", 0) > 0 and cap.get("paid_fallback") is False,
            "quota_unverified",
        )
    if question is None:
        return {"available": True, "billing": p["billing"]}
    result = invoke("run")
    require(result.get("job") == job and result.get("billing") == p["billing"], "receipt_missing")
    require(result.get("api_usd") == 0, "charge_unknown")
    require(
        isinstance(result.get("answer"), str) and 0 < len(result["answer"]) <= 2048, "no_answer"
    )
    return {
        k: result[k]
        for k in ["answer", "billing", "microusd", "api_usd", "decision"]
        if k in result
    }


def execute(p, *args):
    if p["kind"] == "vault" or p["billing"] == "api":
        raise ValueError("direct_4allpass_required")
    require(p["kind"] in ("cli", "cloud", "local"), "runtime_unknown")
    if p["billing"] == "local":
        require(p["kind"] != "cloud", "cloud_event_only")
        return local(p, *args[:1])
    require(p["billing"] == "quota" and p["kind"] in ("cli", "cloud"), "quota_only")
    return connector(p, *args)


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(
        description="KirOS Hausmeister · getrennte Rolle ohne Team. Einrichtung pausiert zunächst."
    )
    ap.add_argument(
        "action", choices=["setup", "status", "test", "activate", "pause", "run", "tick", "history"]
    )
    ap.add_argument("--profile", default="default")
    ap.add_argument("--storage", action="store_true", help="Lokale Speicherpflege ohne Modell")
    ap.add_argument("--kind", choices=KINDS)
    ap.add_argument("--model")
    ap.add_argument("--app", choices=RULES)
    ap.add_argument("--at", help="event oder HH:MM Ortszeit")
    ap.add_argument("--port", type=int)
    ap.add_argument(
        "--adapter", type=Path, help="Absoluter Pfad zu einem geprüften eigenen Connector"
    )
    ap.add_argument("--account", help="TollGate-Konto-ID, niemals ein Schlüssel")
    ap.add_argument("--cap", type=int, default=500)
    ap.add_argument("--event")
    ap.add_argument("--input", type=Path, help="Freigegebener Kurzbericht, maximal 1024 Bytes")
    a = ap.parse_args()
    require(re.fullmatch("[a-z][a-z0-9-]{0,40}", a.profile), "profile")
    if a.storage:
        from storage import command

        require(
            a.action in ("setup", "activate", "pause", "status", "tick", "history"),
            "storage_action",
        )
        print(json.dumps(command(a.action, a.profile), ensure_ascii=False))
        return
    home = ROOT / a.profile
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (home / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    cfg = home / "profile.json"
    p = json.loads(cfg.read_text()) if cfg.exists() else {}
    if a.action == "setup":
        a.at = a.at or p.get("at", "event")
        a.port = a.port or p.get("port", 11434)
        require(not p.get("active"), "pause_first")
        require(
            a.kind
            and a.model
            and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,100}", a.model)
            and not a.model.startswith("sk-"),
            "model",
        )
        require(a.app or p.get("app"), "app")
        require(
            a.at == "event" or re.fullmatch("(?:[01][0-9]|2[0-3]):[0-5][0-9]", a.at), "schedule"
        )
        require(0 < a.port < 65536 and 0 < a.cap <= 5000000, "bounds")
        mode = (
            "api"
            if a.kind == "vault"
            else "quota"
            if a.kind == "cloud" or a.kind == "cli" and a.adapter
            else "local"
        )
        if mode == "api":
            require(not a.adapter, "direct_4allpass_required")
            require(
                a.account
                and re.fullmatch("[a-z][a-z0-9_-]{0,47}", a.account)
                and not a.account.startswith("sk-"),
                "account_id",
            )
        if mode == "quota":
            require(a.adapter and a.adapter.is_absolute(), "connector_required")
        require(a.kind != "cloud" or a.at == "event", "cloud_event_only")
        p = dict(
            active=False,
            host="cloud" if a.kind == "cloud" else sys.platform,
            app=a.app or p["app"],
            kind=a.kind,
            model=a.model,
            port=a.port,
            billing=mode,
            at=a.at,
            scope="read-only",
            account=a.account if mode == "api" else None,
            cap=a.cap if mode == "api" else 0,
            adapter=str(a.adapter) if mode == "quota" else None,
            pin=tag(a.adapter.read_bytes()) if mode == "quota" else None,
        )
        store(cfg, p)
    require(p, "not_configured")
    if a.action == "history":
        for f in sorted(home.glob("job-*.json")):
            print(f.read_text())
        return
    if a.action == "test":
        print(json.dumps(execute(p)))
        return
    if a.action in ("activate", "pause"):
        if a.action == "activate":
            execute(p)
        p["active"] = a.action == "activate"
        store(cfg, p)
    if a.action not in ("run", "tick"):
        print(json.dumps(p))
        return
    now = dt.datetime.now().astimezone()
    if a.action == "tick":
        if p["active"] and (ROOT / ".storage-v1/enabled").is_file():
            from storage import scheduled

            try:
                scheduled(a.profile)
            except Exception:
                print("storage_tick_held", file=sys.stderr)
        if not p["active"] or p["at"] == "event" or now.strftime("%H:%M") < p["at"]:
            return
        a.event = "daily-" + now.date().isoformat()
    require(
        p["active"] and a.event and re.fullmatch("[A-Za-z0-9_-]{1,60}", a.event),
        "inactive_or_event_missing",
    )
    f = home / ("job-" + a.event + ".json")
    if f.exists():
        print(f.read_text())
        return
    context = a.input.read_text().strip() if a.input else ""
    require(
        len(context.encode()) <= 1024 and not re.search("sk-|Bearer |PRIVATE KEY", context),
        "input_rejected",
    )
    question = RULES[p["app"]] + " " + context
    record = dict(
        event=a.event,
        app=p["app"],
        model=p["model"],
        runtime=p["kind"],
        started=now.isoformat(),
        state="unconfirmed",
    )
    store(f, record)
    result = execute(p, question, a.profile + "-" + a.event)
    require(not re.search("sk-|Bearer |PRIVATE KEY", result["answer"]), "output_rejected")
    record.update(state="completed", result=result)
    store(f, record)
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        code = (
            str(e)
            if type(e) is ValueError and re.fullmatch("[a-z0-9_]+", str(e))
            else type(e).__name__
        )
        print(code, file=sys.stderr)
        sys.exit(2)
