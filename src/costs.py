"""Cost and hours per video (playbook v4): what each video cost in money, people's minutes and machine time,
so the factory can see what to cut, and, once the channel earns, what each video made.

    python -m factory cost --slug <ep> --tool elevenlabs --usd 1.80 --what "VO take 2"
    python -m factory cost --slug <ep> --tool owner --minutes 12 --who owner --what "sample shots and proof"
    python -m factory cost --slug <ep>                  # the totals
    python -m factory cost --channel <slug>             # the channel's average per video

Money and people's minutes are logged by whoever spent them (the Grok bot logs the paid tool calls it makes;
the owner's minutes are logged by the bot when the owner approves something, or by hand). Machine minutes are
counted from the engine's own jobs and renders, never typed. Revenue comes from the results check (stage 22)
once the money sign-in exists. Subscriptions (Artlist, ElevenLabs, Claude, ChatGPT) are a monthly figure in the
channel file, "costs": {"monthly_usd": 0, "target_usd": 60}, spread over the videos posted that month.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import channels, db, learn, pipeline

WHO = ("owner", "bot", "person")  # person: an assistant or editor


def _file(p: dict) -> Path:
    return pipeline.pdir(p) / "qa" / "costs.json"


def entries(p: dict) -> list[dict]:
    f = _file(p)
    return json.loads(f.read_text()) if f.is_file() else []


def add(slug: str, tool: str, usd: float = 0.0, minutes: float = 0.0, who: str = "bot", what: str = "") -> dict:
    p = pipeline.project(slug)
    if who not in WHO:
        raise ValueError(f"who is one of {', '.join(WHO)}")
    if usd < 0 or minutes < 0:
        raise ValueError("money and minutes are never negative")
    if not usd and not minutes:
        raise ValueError("log some money (--usd) or some minutes (--minutes)")
    e = {
        "at": db.now(),
        "tool": " ".join(str(tool).split())[:40],
        "usd": round(float(usd), 2),
        "minutes": round(float(minutes), 1),
        "who": who,
        "what": " ".join(str(what).split())[:200],
    }
    all_ = [*entries(p), e]
    f = _file(p)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(all_, indent=2))
    db.audit(p["id"], who, "cost", {"tool": e["tool"], "usd": e["usd"], "minutes": e["minutes"]})
    return summary(p)


def _span(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return max(0.0, (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60)


def machine_minutes(p: dict) -> float:
    jobs = db.rows(
        "SELECT started_at, finished_at FROM jobs WHERE project_id=? AND finished_at IS NOT NULL", (p["id"],)
    )
    # 2.64: the minutes of job rows removed for their age are kept as one number (cleanup.old_rows)
    kept = db.one("SELECT value FROM owner_state WHERE project_id=? AND key='job_minutes_pruned'", (p["id"],))
    try:
        before = float(json.loads(kept["value"])) if kept else 0.0
    except (ValueError, TypeError):
        before = 0.0
    return round(before + sum(_span(j["started_at"], j["finished_at"]) for j in jobs), 1)


def summary(p: dict) -> dict:
    es = entries(p)
    by_tool: dict[str, float] = {}
    for e in es:
        by_tool[e["tool"]] = round(by_tool.get(e["tool"], 0) + e["usd"], 2)
    usd = round(sum(e["usd"] for e in es), 2)
    people = {w: round(sum(e["minutes"] for e in es if e["who"] == w), 1) for w in WHO}
    revenue = None
    for e in learn.entries(p["slug"]):
        r = (e.get("numbers") or {}).get("revenue_usd")
        if r is not None:
            revenue = round(float(r), 2)  # the newest reading wins (entries are in order)
    return {
        "usd": usd,
        "by_tool": dict(sorted(by_tool.items(), key=lambda x: -x[1])),
        "owner_minutes": people["owner"],
        "people_minutes": round(sum(people.values()), 1),
        "machine_minutes": machine_minutes(p),
        "revenue_usd": revenue,
        "profit_usd": round(revenue - usd, 2) if revenue is not None else None,
        "logged": len(es),
    }


def channel(slug: str) -> dict:
    """Averages over the channel's videos that have any cost logged, plus the monthly share and the target."""
    ch = channels.load(slug)
    cfg = ch.get("costs") or {}
    rows = []
    for p in db.rows("SELECT * FROM projects WHERE channel=? AND cancelled_at IS NULL ORDER BY slug", (ch["name"],)):
        s = summary(p)
        if s["logged"] or s["machine_minutes"]:
            rows.append({"slug": p["slug"], "title": p["title"], **s})
    n = len(rows) or 1
    return {
        "channel": ch["name"],
        "videos": rows,
        "avg_usd": round(sum(r["usd"] for r in rows) / n, 2),
        "avg_owner_minutes": round(sum(r["owner_minutes"] for r in rows) / n, 1),
        "avg_machine_minutes": round(sum(r["machine_minutes"] for r in rows) / n, 1),
        "monthly_usd": float(cfg.get("monthly_usd") or 0),
        "target_usd": cfg.get("target_usd"),
    }


def line(s: dict) -> str:
    """One plain line for the dashboard and the weekly review."""
    out = f"${s['usd']:.2f}, people {s['people_minutes']:g} min (owner {s['owner_minutes']:g}), machine {s['machine_minutes']:g} min"
    if s.get("revenue_usd") is not None:
        out += f", earned ${s['revenue_usd']:.2f}"
    return out
