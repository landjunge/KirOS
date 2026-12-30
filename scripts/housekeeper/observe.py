"""Read-only Debian job. Run next to the existing owner session binding."""

import datetime as dt
import json
import os
import sqlite3
import urllib.request
from decimal import Decimal
from pathlib import Path

from identity import verify, work

MODEL = "deepseek/deepseek-v4.1-flash"


def observe():
    role = verify()
    cfg = json.loads((work / "hausmeister-profile.json").read_text())
    if not role or role["session_id"] != cfg["session"] or role["role"] != "housekeeper":
        raise RuntimeError("session")
    path = Path.home() / ".local/share/tollgate-server/data/provider.db"
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.execute("pragma query_only=ON")
    db.execute("begin")
    health = db.execute(
        "select last_ok_at,consecutive_failures,stale from source_health where "
        "provider_id='openrouter' and source_id='or_models_api'"
    ).fetchone()
    prices = dict(
        db.execute(
            "select component, amount from price where provider_id='openrouter' and "
            "model_id=? and rev_to is null and currency='USD' and unit='1M_tokens' and "
            "component in ('input','output')",
            (MODEL,),
        )
    )
    events = dict(
        db.execute(
            "select kind,count(*) from update_event where provider_id='openrouter' and "
            "datetime(created_at)>datetime('now','-24 hours') group by kind"
        )
    )
    db.close()
    url = "https://openrouter.ai/api/v1/models/" + MODEL + "/endpoints"
    live = None
    count = None
    try:
        with urllib.request.urlopen(url, timeout=12) as res:
            data = json.load(res)["data"]
            if data["id"] != MODEL or res.geturl() != url:
                raise ValueError
        pairs = []
        for endpoint in data["endpoints"]:
            p = endpoint["pricing"]
            a, b = (Decimal(p[k]) * 1000000 for k in ("prompt", "completion"))
            if (
                a > 0
                and b > 0
                and all(
                    Decimal(p.get(k) or 0) == 0
                    for k in ("request", "internal_reasoning", "web_search")
                )
            ):
                pairs.append((a, b))
        count = len(pairs)
        if pairs:
            live = [str(x) for x in min(pairs)]
    except Exception:
        pass
    now = dt.datetime.now(dt.timezone.utc)
    result = {
        "at": now.isoformat(),
        "role": role["role"],
        "session": role["session_id"],
        "app": "TollGate",
        "model": MODEL,
        "source": url,
        "source_health": health,
        "events_24h": events,
        "catalog_usd_per_million": prices,
        "eligible_endpoints": count,
        "lowest_pair": live,
        "difference": None
        if not live or len(prices) != 2
        else any(
            Decimal(prices[k]) != Decimal(v) for k, v in zip(("input", "output"), live, strict=True)
        ),
    }
    folder = work / "observations"
    folder.mkdir(mode=0o700, exist_ok=True)
    name = now.strftime("%Y%m%dT%H%M%S%fZ")
    with (folder / (name + ".tmp")).open("x") as out:
        json.dump(result, out)
        out.flush()
        os.fsync(out.fileno())
    (folder / (name + ".tmp")).rename(folder / (name + ".json"))
    print(name, "difference", result["difference"], "endpoints", count)


if __name__ == "__main__":
    observe()
    if (Path.home() / ".local/state/kiros/housekeeper/.storage-v1/enabled").is_file():
        try:
            from storage import scheduled

            scheduled("observer")
        except Exception:
            print("storage_tick_held")
