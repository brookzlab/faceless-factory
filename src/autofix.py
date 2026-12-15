"""The self fix loop (owner, 2026-11-03: "When something bad happens, like some generation is bad, I don't have to redo
it. The automation will review and see what's wrong, fix it, and then move forward when everything is fine.").

For each shot: run the picture check (four looks by two model families, factory.anatomy v7). A picture that passes is
cleared in Review with no tap from the owner. 3.05: a finding counts only when a second, blind look confirms the same
defect on the same picture (factory.confirm); anything else is a note on the shot. A picture that fails is remade with the check's reasons written into its
prompt, then checked again, up to MAX_TRIES remakes, and only while the video's picture cap has room
(factory.pictures). The owner sees only what still fails after the last try, or what is waiting because the cap is
used up.

Redo comes back (2.59, owner 2026-11-10: "if I tap redo, its over, its only once and I have to approve it or not"):
a shot HE sent back is remade exactly once, with his note in the prompt, and the new picture goes straight back to him
with the check's verdict beside it. The loop never clears it and never remakes it again; only his tap does.

A try is counted only when a new picture exists. "Could not make one" (the network, the disk, Codex signed out, a
time out) pauses the shot with the reason and is tried again later by itself; a refusal that will not pass (a
missing sheet) goes to him at once with the reason. Neither uses a try.

    python -m factory autofix --slug ykk                 # every shot
    python -m factory autofix --slug ykk --ids YKK-091   # one shot (what a Redo in the app wakes)
"""

from __future__ import annotations

from . import db, pipeline
from .remakes import MAX_TRIES  # the one place the number lives (5 since 2.59)


def fix_line(fails: list[dict], owner_note: str = "") -> str:
    """What the next try must fix, in the prompt's own words."""
    parts = []
    if owner_note:
        parts.append(f"The owner sent the last picture back: {owner_note}")
    seen = set()
    for f in fails:
        ev = " ".join(str(f.get("evidence", "")).split())[:300]
        if ev and ev not in seen:
            seen.add(ev)
            parts.append(f"Fix: {ev}")
    return "\n".join(parts[:8])


def _clear(slug: str, sid: str, fp: str) -> None:
    from . import visual_review

    visual_review.save(
        slug,
        sid,
        fp,
        {
            "verdict": "pass",
            "confidence": 1.0,
            "summary": "Passed the picture check: hands and arms, faces and objects against the sheets, period and "
            "place, the story line, and the owner's rules",
            "issues": [],
        },
        "picture check",
    )


def _stuck(slug: str, sid: str, fp: str, fails: list[dict], why: str) -> None:
    from . import visual_review

    cat = {"hands": "anatomy", "period": "period", "match": "identity"}
    issues = [
        {
            "category": cat.get(visual_review.flag_kind(str(f.get("evidence", ""))), "story"),
            "severity": "major",
            "evidence": (" ".join(str(f.get("evidence", "")).split()) or "the picture check failed")[:1500],
            "correction": "Remake it so this is fixed",
        }
        for f in fails[:20]
    ] or [{"category": "story", "severity": "major", "evidence": why[:1500], "correction": "Look at it"}]
    visual_review.save(
        slug, sid, fp, {"verdict": "fail", "confidence": 1.0, "summary": why[:2000], "issues": issues}, "picture check"
    )


def _flag(slug: str, sid: str, fp: str, fails: list[dict]) -> None:
    """The check's verdict on the new picture of a shot he sent back: shown to him, never a "gave up"."""
    _stuck(slug, sid, fp, fails, "The check flagged this new picture; it waits for your Approve or Redo")


def _check_words(g: dict | None) -> dict:
    if not g:
        return {"verdict": "", "text": "The check could not look at it yet"}
    if g["verdict"] == "PASS":
        return {"verdict": "PASS", "text": "The check passed it"}
    why = "; ".join(" ".join(str(f.get("evidence", "")).split())[:200] for f in g.get("fails", [])[:3])
    return {"verdict": "FAIL", "text": f"The check flagged it: {why}" if why else "The check flagged it"}


def _picture(row: dict | None) -> str:
    return (row or {}).get("picture") or (row or {}).get("fingerprint") or ""


def run(slug: str, ids: list[str] | None = None, log=print, gate=None, make=None, per_shot: bool = False) -> dict:
    """Check, remake and check again until every shot passes, is out of tries or is paused (3.04: there is no picture cap). A
    shot the owner sent back is remade once and handed back to him (out["back"])."""
    from . import anatomy, lanes, remake, remakes, standard, visual_review

    # 2.82, one picture standard: the check's own looks plus every picture rule the proof and the render hold a
    # picture to (factory.standard), so a shot cleared here is never refused there
    gate = gate or (lambda s, todo: standard.gate(s, todo, log=log))
    make = make or (lambda s, sid, fix: remake.remake(s, [sid], fix))
    p = pipeline.project(slug)

    def report():
        # 3.06 (owner's plan of 2026-11-14, item 12): the check line asks for its own shots only. Until 3.05 every
        # check of one picture read the whole video's review about twice (360 shots built for each of 360 checks).
        if per_shot and ids:
            return visual_review.shot_rows(slug, ids)
        return {r["scene_id"]: r for r in visual_review.report(slug)["rows"]}

    rows = report()
    todo = [sid for sid, r in rows.items() if r["status"] not in ("missing", "shared") and (not ids or sid in ids)]
    out = {"passed": [], "stuck": [], "remade": 0, "back": [], "paused": [], "why": "", "deferred": []}
    in_a_row = 0  # "could not make one" in a row: at PAUSE_AFTER the cause is not one shot, so the round ends

    def hold(sid: str, why: str) -> None:
        if sid not in out["paused"]:
            out["paused"].append(sid)
        out["why"] = out["why"] or why

    first = True
    while todo:
        # 2.59: a shot he sent back whose new picture waits for his tap is left alone: not checked again, not
        # cleared, not remade. Only his Approve or Redo moves it.
        items = remakes._load(p)["items"]
        if not first:  # 3.05: the rows read a moment ago above are used for the first round (one read less a shot)
            rows = report()
        first = False
        waits = [sid for sid in todo if remakes.came_back(items.get(sid) or {}, rows.get(sid))]
        out["back"] += [sid for sid in waits if sid not in out["back"]]
        todo = [sid for sid in todo if sid not in waits]
        if not todo:
            break
        try:
            res = {r["scene_id"]: r for r in gate(slug, todo)}
        except Exception as ex:
            if not anatomy.usage_out(ex):
                raise
            # 3.05: the ChatGPT plan's usage ran out while a picture was being CHECKED. Nothing was found and no
            # try is used: the round ends here, the job writes the wait down (factory.usage) and the checks start
            # again by themselves when the usage is back.
            out["usage"] = str(ex)[:300]
            log("the plan's usage ran out during the picture checks; no try used, the checks wait for it to come back")
            break
        rows = report()
        again = []
        # 3.73 (round 3): each write of the queue file in this loop is this one shot's entry, put into the file
        # as it is now under the lock that holds between processes (remakes.each_shot)
        for sid in remakes.each_shot(todo):
            g, row = res.get(sid), rows.get(sid)
            if not g or not row:
                continue
            # the owner's Approve on this very picture is final: hands off. 3.01: an Approve Claude gave for him is
            # final only while the check passes the picture; it never settles a fail.
            if row.get("decision") == "accept" and (row.get("decided_by") != "claude" or g["verdict"] == "PASS"):
                out["passed"].append(sid)
                continue
            data = remakes._load(p)
            e = data["items"].setdefault(sid, {})
            if remakes.came_back(e, row):  # 2.59: it waits for his tap; no check clears it or remakes it
                out["back"].append(sid)
                continue
            owner_no = row.get("decision") == "reject"  # the owner's Redo on this very picture is final
            his = remakes.owes_tap(e, row)  # he sent this shot back and has not tapped on it since
            if g["verdict"] == "UNGATED" and g.get("deferred") and not owner_no:
                # 3.73 (round 3): the video wide rules were put off for this shot (standard.Deferred). Nothing
                # went wrong, so it is not paused; nothing is known yet, so it is not cleared. The job's closing
                # pass checks it once more, and until then it reads "not checked yet" (anatomy.standing).
                if sid not in out["deferred"]:
                    out["deferred"].append(sid)
                continue
            if g["verdict"] == "UNGATED" and not owner_no:
                # 2.99 (post-upload audit, 2026-11-13; NO FALSE STOPS): not one look of the check could finish on this
                # picture. Nothing was found, so it is not remade, not flagged and not cleared: the shot is paused
                # like a picture that could not be made, and the check tries again by itself.
                d = remakes.pause(e, g.get("unfinished") or "the picture check did not finish", pic=row.get("picture"))
                e["paused"]["check"] = True
                remakes._save(p, data)
                hold(sid, d["why"])
                log(f"{sid}: the picture check did not finish; nothing is remade and it tries again by itself")
                continue
            if (e.get("paused") or {}).get("check"):  # the check answered this time: that pause is over
                e.pop("paused", None)
                remakes._save(p, data)
            if g["verdict"] == "PASS" and not owner_no:
                if his:  # the picture changed some other way since his Redo: it still waits for his tap
                    remakes.landed(e, row, _check_words(g))
                    remakes._save(p, data)
                    out["back"].append(sid)
                if row["status"] not in ("pass", "accepted"):
                    _clear(slug, sid, row["fingerprint"])
                if not his:
                    out["passed"].append(sid)
                continue
            tries = int(e.get("tries", 0))
            fails = [] if g["verdict"] == "PASS" else g.get("fails", [])
            # 3.04 (Rolex, 2026-11-14: six shots drawn 18 times for a tag no drawing could change): every failure
            # carries a typed cause, and only what a look saw in the picture (visual_defect) is ever redrawn or
            # uses a try. A fault of the list (metadata) is logged and the picture stands on its looks. A sheet or
            # reference that is not there (missing_reference) comes to him at once with the reason, as before,
            # with no picture spent. A check that could not run (checker_error) is tried again by itself.
            real = anatomy.redraw_fails(fails)
            if fails and not real and not owner_no:
                causes = sorted({anatomy.cause_of(f) for f in fails})
                why = " ".join(str(fails[0].get("evidence", "")).split())[:300]
                db.audit(p["id"], "system", "picture_not_redrawn",
                         {"scene": sid, "causes": causes, "why": why, "tries_used": 0})  # fmt: skip
                if "missing_reference" in causes:
                    e["last_error"] = why
                    remakes._save(p, data)
                    _stuck(slug, sid, row["fingerprint"], fails, f"{remakes.COULD_NOT}: {why}")
                    out["stuck"].append(sid)
                    log(
                        f"{sid}: a sheet or reference picture is missing, so nothing is redrawn and no try is used: {why}"
                    )
                elif "checker_error" in causes:
                    d = remakes.pause(e, why or "the picture check did not finish", pic=row.get("picture"))
                    e["paused"]["check"] = True
                    remakes._save(p, data)
                    hold(sid, d["why"])
                    log(f"{sid}: a check could not run; nothing is redrawn and it tries again by itself ({why})")
                else:  # the list of who is in the shot was wrong, never the picture
                    if his:
                        remakes.landed(e, row, _check_words({"verdict": "PASS"}))
                        remakes._save(p, data)
                        out["back"].append(sid)
                    if row["status"] not in ("pass", "accepted"):
                        _clear(slug, sid, row["fingerprint"])
                    if not his:
                        out["passed"].append(sid)
                    log(f"{sid}: the list of who is in the shot was wrong, not the picture; written to the log, "
                        f"nothing is redrawn ({why})")  # fmt: skip
                continue
            if real and not owner_no:
                fails = real  # a new drawing is told only what a drawing can fix
            if not owner_no and tries >= MAX_TRIES:
                _stuck(slug, sid, row["fingerprint"], fails, f"Still wrong after {MAX_TRIES} tries")
                out["stuck"].append(sid)
                continue
            if d := remakes.paused(e):  # "could not make one" a moment ago: it waits its turn, no try used
                hold(sid, d["why"])
                continue
            if in_a_row >= remakes.PAUSE_AFTER:  # the cause is not this shot: no picture is spent on finding out
                remakes.pause(e, out["why"], pic=row.get("picture"))
                remakes._save(p, data)
                hold(sid, out["why"])
                continue
            # 2.59 (audit H5): his note is in the prompt of his Redo's remake and of every try until his next tap
            note = (e.get("back") or {}).get("note", "") if his or owner_no else ""
            if owner_no:
                note = row.get("reason") or note
            fix = fix_line(fails, note)
            if owner_no and not e.get("back"):
                # a Redo that reached the loop without the queue is his Redo all the same
                e["back"] = {"note": note, "old": row.get("picture") or "", "at": db.now()}
            e.update(auto=True, last_error=fix[:300])
            remakes._save(p, data)
            before = _picture(row)
            try:
                make(slug, sid, fix)
            except lanes.DailyLimit:
                out.setdefault("waiting_day", []).append(sid)
                rest = todo[todo.index(sid) + 1 :] if sid in todo else []
                out["waiting_day"] += [x for x in rest if x not in out["waiting_day"]]
                log(f"{sid}: today's picture budget is used; the rest go on tomorrow")
                todo = []
                again = []
                break
            except remakes.MAKE_ERRORS as ex:
                data = remakes._load(p)
                e = data["items"].setdefault(sid, {})
                if anatomy.said_usage(ex):
                    # 3.04 (owner, 2026-11-14: "it's just until the usage stops"): Codex said the plan's picture
                    # usage ran out. Nothing is wrong with this shot and no try is used: the round ends here, the
                    # job writes the wait down (factory.usage) and the work starts again by itself.
                    out["usage"] = str(ex)[:300]
                    log(f"{sid}: the plan's picture usage ran out; no try used, the round waits for it to come back")
                    todo = []
                    again = []
                    break
                if remakes.passing(ex):  # 2.59 (audit H6): not a wrong picture, so not a try: pause, try later
                    d = remakes.pause(e, str(ex), pic=row.get("picture"))
                    remakes._save(p, data)
                    in_a_row += 1
                    hold(sid, d["why"])
                    last = " ".join(str(getattr(ex, "last", "") or "").split())[:200]  # 3.01: Codex's own last line
                    log(f"{sid}: could not make a picture, no try used ({d['why']})"
                        + (f" [Codex: {last}]" if last else "") + "; it tries again by itself")  # fmt: skip
                elif owner_no:  # refused for a reason that will not pass: his call, with the reason
                    e["refused"] = {"fp": remakes._pic(row), "why": str(ex)[:300]}
                    e["last_error"] = str(ex)[:300]
                    remakes._save(p, data)
                    out["stuck"].append(sid)
                    log(f"{sid}: could not be remade: {ex}")
                else:
                    e["last_error"] = str(ex)[:300]
                    remakes._save(p, data)
                    _stuck(slug, sid, row["fingerprint"], fails, f"{remakes.COULD_NOT}: {str(ex)[:300]}")
                    out["stuck"].append(sid)
                    log(f"{sid}: could not be remade: {ex}")
                continue
            new = report().get(sid)
            data = remakes._load(p)
            e = data["items"].setdefault(sid, {})
            if not new or _picture(new) == before:  # nothing new came in: "could not make one", no try
                d = remakes.pause(e, "no new picture came in", pic=row.get("picture"))
                remakes._save(p, data)
                in_a_row += 1
                hold(sid, d["why"])
                log(f"{sid}: no new picture came in, no try used; it tries again by itself")
                continue
            in_a_row = 0
            out["remade"] += 1
            e.pop("paused", None)
            if owner_no or his:
                # His Redo: this one new picture goes back to him. The check looks once, for him to read.
                try:
                    g2 = next((r for r in gate(slug, [sid]) if r["scene_id"] == sid), None)
                except Exception as ex:  # noqa: BLE001 - a check that cannot run never holds his picture back
                    g2 = None
                    log(f"{sid}: the check could not look at the new picture: {ex}")
                if g2 and g2["verdict"] == "UNGATED":  # 2.99: a check that did not finish says nothing about it
                    g2 = None
                words = _check_words(g2)
                remakes.landed(e, new, words)
                remakes._save(p, data)
                try:
                    if g2 and g2["verdict"] == "PASS":
                        _clear(slug, sid, new["fingerprint"])
                    elif g2:
                        _flag(slug, sid, new["fingerprint"], g2.get("fails", []))
                except ValueError as ex:
                    log(f"{sid}: the check's verdict could not be saved: {ex}")
                out["back"].append(sid)
                log(f"{sid}: remade once with your note; it waits for your Approve or Redo ({words['text']})")
                continue
            e["tries"] = tries + 1  # a try is a new picture the factory made by itself
            remakes._save(p, data)
            again.append(sid)
            log(f"{sid}: remade (try {tries + 1} of {MAX_TRIES})")
        todo = again
    db.audit(p["id"], "system", "autofix", {k: v for k, v in out.items()})
    out["text"] = (
        f"{len(out['passed'])} passed, {out['remade']} remade, {len(out['stuck'])} still wrong after {MAX_TRIES} tries"
        + (f", {len(out['back'])} back with you for Approve or Redo" if out["back"] else "")
        + (f", {len(out['paused'])} paused ({out['why']}), tried again later" if out["paused"] else "")
        + (", the plan's picture usage ran out, so the rest wait for it to come back" if out.get("usage") else "")
    )
    return out
