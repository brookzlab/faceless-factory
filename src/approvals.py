"""The go for the one render and the owner's upload yes (owner, 2026-10-31: "Add it").

Nothing uploads without the owner's own word, never on a mailbox task (AGENTS.md). He taps a button in the app, the
engine records the tap as his yes for exactly what it was shown:

- **The render** (2.86, owner 2026-11-12: "go straight to the full render, and if there are any mistakes, we just
  re-render again"): no tap. When the master timeline passes and `ready` has written READY.ok for the current
  pictures, narration and sound, the factory starts ONE full quality render of exactly that state by itself
  (auto_render, called by heal.run). The go is written down the same way a tap was (READY.ok's fingerprint, used
  once), so there is never a second render of the same state. He approves the render after he has watched it.
- **Approve the upload**: shown when the owner approved the upload pack and `youtube plan` says READY. The yes
  covers ONE private, scheduled upload of exactly that pack (its fingerprint). Never public: the upload code
  only ever sends private with a publish time. Since 2.37 the tap starts that upload itself, as an upload job
  (owner, 2026-11-05: the app is where he does everything; YKK's upload still needed his word in Brain's chat).

By hand, `factory render --slug <ep> --approved` or `factory youtube upload --slug <ep> --approved`. Both
refuse unless the go matches the current state, and use it up. Anything that changes after it (a picture, the
voice, the pack) makes it stale. A mailbox task never counts as a tap.

State lives in the episode folder, qa/approvals.json."""

from __future__ import annotations

import json
from pathlib import Path

from . import db, pipeline

KINDS = ("render", "upload", "look")
LABEL = {"render": "Approve the render", "upload": "Approve the upload", "look": "Make the pictures"}
COMMAND = {
    "render": "./.venv/bin/python -m factory render --slug {slug} --approved",
    "upload": "./.venv/bin/python -m factory youtube upload --slug {slug} --approved",
    # Make the look: the character census and sheets, then the style frames. Since 2.48 (owner, 2026-11-07: "I
    # don't need the looks ... Just show me the shots") nobody taps or reviews the look.
    # 3.04 (Rolex, 2026-11-14: the look step drew scene pictures one at a time for 34 minutes while the fast batch
    # job could not start): the step ENDS after the last style frame. It never draws a scene picture. The factory
    # starts its own batch picture job once, the moment the look is set (lock_look).
    # 3.06 (owner's plan of 2026-11-14, item 5; Rolex: the step drew 76 sheets, then the three style frames one
    # after another): the factory makes the census and every sheet by itself, as its own job, started the moment
    # the look starts (sheetjobs.start). The step is only the three style frames, drawn at the same time.
    "look": "the three style frames, all at the same time, with ONE command: ./.venv/bin/python -m factory "
    'styleframe --slug {slug} --id SF1 --prompt-file <file in the video folder> --goal "<one or two plain '
    'sentences: what this frame must achieve, its place, time and mood>" --id SF2 --prompt-file <file> --goal '
    '"<...>" --id SF3 --prompt-file <file> --goal "<...>". Write the three prompt files first. The factory makes '
    "the list of who and what repeats and every character and object sheet by itself, as its own job, beside "
    "this step: do not run census or sheets yourself, and do not wait for them. If a style frame fails, draw "
    "that one again with the same command and its own --id. The look has no review by the owner (2026-11-07): "
    "the last style frame sets it by itself. Then STOP: this step is done. Never draw a scene picture in this "
    "step. The factory starts the scene pictures by itself, as its own job, the moment the look is set and the "
    "sheets are in",
}


def _path(p: dict) -> Path:
    return pipeline.pdir(p) / "qa" / "approvals.json"


def _load(p: dict) -> dict:
    """2.60 (audit M4): the taps are read from the database. qa/approvals.json is a copy and is never read back,
    so a worker step that writes a tap into the video's folder approves nothing."""
    from . import ownerstate

    d = ownerstate.get(p, "approvals", {})
    return d if isinstance(d, dict) else {}


def _save(p: dict, data: dict) -> None:
    from . import ownerstate

    ownerstate.put(p, "approvals", data)
    ownerstate.copy(_path(p), data)


def current(slug: str, kind: str) -> dict:
    """What a tap would approve right now: {"fingerprint", "what"}, or {"why"} when there is nothing to approve."""
    from . import ready

    p = pipeline.project(slug)
    root = pipeline.pdir(p)
    if kind == "render":
        from . import picapproval

        if hold := picapproval.holds(slug):  # 3.04: no render of pictures he has not approved himself
            return {"why": f"the pictures wait for your approval ({hold})"}
        f = root / ready.READY_FILE
        try:
            made = json.loads(f.read_text()) if f.is_file() else None
        except ValueError:
            made = None
        if not made:
            return {"why": "ready has not passed yet"}
        fp = ready.fingerprint(slug)
        if made.get("fingerprint") != fp:
            return {"why": "something changed since ready passed: run ready again"}
        if not ready.is_real(p["id"]):
            return {"why": "placeholder narration: a test render needs no approval"}
        busy = db.one(
            "SELECT id FROM jobs WHERE project_id=? AND kind='render' AND status IN ('queued','running')", (p["id"],)
        )
        if busy:
            return {"why": f"render job {busy['id']} is already queued"}
        after = db.one(
            "SELECT id FROM renders WHERE project_id=? AND created_at>=? ORDER BY id DESC LIMIT 1",
            (p["id"], made.get("made") or ""),
        )
        if after:
            return {"why": f"render {after['id']} was made after ready passed"}
        return {"fingerprint": fp, "what": "one render of exactly what ready checked"}
    if kind == "upload":
        from . import publish, youtube

        try:
            with youtube.without_safety():  # 2.64: only "may it start" is asked here, on every Home read
                pl = youtube.plan(slug)
        except (OSError, ValueError, KeyError) as e:
            return {"why": f"the upload plan could not be made: {e}"}
        if (pl.get("done") or {}).get("video_id"):
            return {"why": "already uploaded"}
        if not pl.get("ok"):
            return {"why": "; ".join(pl.get("problems") or ["the upload plan is not ready"])}
        stale = newer_cut(slug, p)
        if stale:
            return {"why": stale}
        fp = (publish.card(slug).get("pack") or {}).get("fingerprint") or ""
        if not fp:
            return {"why": "no upload pack"}
        # The day is part of the yes (2.37, owner 2026-11-05: YKK moved from Nov 19 to Nov 14 after his tap).
        return {
            "fingerprint": upload_fp(fp, pl),
            "what": f"one private upload, scheduled for {pl.get('planned') or 'its date'}",
        }
    if kind == "look":
        return _look(p)
    raise ValueError(f"unknown approval {kind!r}")


def look_made(p: dict) -> tuple[int, int]:
    """(style frames imported, style frames the channel wants)."""
    want = len(pipeline.meta(p).get("style_frames") or [])
    have = db.one(
        "SELECT COUNT(DISTINCT scene_id) n FROM assets WHERE project_id=? AND kind='style_frame' AND active=1",
        (p["id"],),
    )["n"]
    return have, want


def _look(p: dict) -> dict:
    """Make the look: after the script and the voice (the order: script, fact check, voice, then pictures), while
    the look's style frames are not made yet."""
    from . import package

    if package.waiting(p):
        return {"why": "the titles and thumbnails come first"}
    st = {s["key"]: s["status"] for s in db.rows("SELECT key, status FROM stages WHERE project_id=?", (p["id"],))}
    if st.get("reference_style") == "completed":
        return {"why": "the look is approved"}
    if st.get("source") != "completed" or not pipeline.scenes(p["id"]):
        return {"why": "the script comes first"}
    if st.get("narration") != "completed":
        return {"why": "the voiceover comes first"}
    have, want = look_made(p)
    if want and have >= want:
        return {"why": "the look is made: it sets itself, no review"}
    sha = (db.one("SELECT script_sha256 FROM projects WHERE id=?", (p["id"],)) or {}).get("script_sha256") or ""
    return {
        "fingerprint": f"look:{sha[:16]}",
        "what": "the style frames and sheets, set by themselves; then the factory's own job makes the scene pictures",
    }


def newer_cut(slug: str, p: dict) -> str:
    """Why the upload pack is for an older cut than the one coming, or "" (owner, 2026-11-01: an earlier pack was built
    from render 105, the chopped ending, while the fixed cut waited for its render; an upload tap then would have
    sent the old cut)."""
    from . import publish, ready, timeline

    busy = db.one(
        "SELECT id FROM jobs WHERE project_id=? AND kind='render' AND status IN ('queued','running')", (p["id"],)
    )
    if busy:
        return f"render job {busy['id']} is running: the pack waits for the new cut"
    # 2.90 (Red Bull, 2026-11-12: an edit step ran `ready` after render 4901 was approved and changed nothing, and
    # the pack then waited for a render that nothing would start): an approved cut that carries the master timeline
    # it was built from, and that timeline is still the video as it is now, is the newest cut. Nothing newer comes.
    cut = publish.approved_render(p)
    try:
        if cut and timeline.render_stamp(cut) and timeline.render_current(slug, cut):
            return ""
    except Exception:  # noqa: BLE001, S110 - a timeline that cannot be read keeps the older reading below
        pass
    try:
        waiting = "fingerprint" in current(slug, "render")
    except (KeyError, OSError, ValueError):
        waiting = False
    if waiting:
        return "a new render is about to start: the pack is for an older cut"
    f = pipeline.pdir(p) / ready.READY_FILE
    try:
        made = (json.loads(f.read_text()) if f.is_file() else {}).get("made") or ""
    except ValueError:
        made = ""
    if made and cut and (cut.get("created_at") or "") < made:
        return "ready passed after the approved cut was made: render and approve the new cut first"
    return ""


def state(slug: str, kind: str) -> dict:
    """waiting (the button shows), approved (tapped, Brain may run it), or none."""
    p = pipeline.project(slug)
    cur = current(slug, kind)
    tap = _load(p).get(kind) or {}
    if "fingerprint" not in cur:
        return {"kind": kind, "status": "none", "why": cur.get("why", "")}
    if tap.get("fingerprint") == cur["fingerprint"] and not tap.get("used"):
        return {"kind": kind, "status": "approved", "at": tap.get("at"), "what": cur["what"]}
    if kind == "upload" and tap.get("fingerprint") == cur["fingerprint"] and _job_running(p, tap.get("note", "")):
        return {"kind": kind, "status": "uploading", "at": tap.get("at"), "what": cur["what"]}  # no second button
    return {"kind": kind, "status": "waiting", "what": cur["what"], "label": LABEL[kind]}


def approve(slug: str, kind: str, who: str = "owner") -> dict:
    """The owner's one tap. Only the app's button calls this, never a bot or a mailbox task."""
    if kind not in KINDS:
        raise ValueError(f"unknown approval {kind!r}")
    if kind == "upload":  # 3.72 (the audit's 4.4, hole 1): the upload is his own tap only, as upload_go is
        from . import picapproval

        if not picapproval.is_owner(who):
            raise ValueError("Only your own tap can approve the upload. Nothing was approved.")
    p = pipeline.project(slug)
    # A second tap does nothing (2.39, owner 2026-11-05: "If I spam that, it's not going to be a good thing").
    busy = db.one(
        "SELECT id FROM jobs WHERE project_id=? AND kind=? AND status IN ('queued','running')", (p["id"], kind)
    )
    if busy and kind in ("render", "upload"):
        return {
            **state(slug, kind),
            "already": True,
            "job": busy["id"],
            "done": f"You already did that: the {kind} is under way",
        }
    if kind == "upload" and (_load(p).get("upload") or {}).get("used") and used_for_current_pack(slug):
        return {**state(slug, kind), "already": True, "done": "You already did that: the video is up"}
    cur = current(slug, kind)
    if "fingerprint" not in cur:
        raise ValueError(f"nothing to approve: {cur.get('why')}")
    data = _load(p)
    data[kind] = {"fingerprint": cur["fingerprint"], "at": db.now(), "by": who, "what": cur["what"]}
    _save(p, data)
    db.audit(p["id"], who, f"{kind}_approved", {"fingerprint": cur["fingerprint"], "what": cur["what"]})
    if not (kind == "look" and who == "system"):  # 2.49: never "You tapped Make the look" for the factory's own start
        _tell(slug, "look_requested" if kind == "look" else f"{kind}_approved", cur["what"])
    if kind == "render":  # the tap starts the render itself (owner, 2026-11-02: the app does everything)
        from . import jobs

        jid = jobs.enqueue(slug, "render")
        use(slug, "render", f"render job {jid}, started by the owner's tap")
        _wake_rendering(slug, jid)
        return {**state(slug, kind), "job": jid}
    if kind == "upload":  # the tap starts the upload itself (2.37): no word in Brain's chat
        from . import jobs

        # The job carries the tap it belongs to: the worker may pick it up before use() below writes the note.
        jid = jobs.enqueue(slug, "upload", {"tap_at": data[kind]["at"], "fingerprint": cur["fingerprint"]})
        use(slug, "upload", job_note(jid))
        return {**state(slug, kind), "job": jid}
    _wake(slug, kind, who)
    return state(slug, kind)


def _job_running(p: dict, note: str) -> bool:
    jid = note.split()[2] if note.startswith("upload job ") else ""
    return bool(
        jid.rstrip(",").isdigit()
        and db.one("SELECT id FROM jobs WHERE id=? AND status IN ('queued','running')", (int(jid.rstrip(",")),))
    )


def upload_fp(pack_fp: str, pl: dict) -> str:
    return f"{pack_fp}@{pl.get('planned') or ''}"


def job_note(jid: int) -> str:
    return f"upload job {jid}, started by the owner's tap"


def check_job(slug: str, jid: int, params: dict | None = None) -> None:
    """The upload job runs only as the owner's tap made it: that tap queued this job, for the pack and the day as
    they are now. A job queued any other way, or a pack or day changed since the tap, sends nothing."""
    from . import publish, youtube

    p = pipeline.project(slug)
    tap = _load(p).get("upload") or {}
    params = params or {}
    if (
        not tap.get("at")
        or params.get("tap_at") != tap.get("at")
        or params.get("fingerprint") != tap.get("fingerprint")
    ):
        raise ValueError(f"upload job {jid} was not started by the owner's Approve the upload: nothing was sent")
    fp = (publish.card(slug).get("pack") or {}).get("fingerprint") or ""
    if not fp or upload_fp(fp, youtube.plan(slug)) != tap.get("fingerprint"):
        raise ValueError(
            "the upload pack or its day changed after the owner's tap: nothing was sent, approve the upload again"
        )


def auto_render(slug: str) -> int | None:
    """2.86 (owner, 2026-11-12: "go straight to the full render ... render full quality so it's ready to post if it
    passes"): the one full quality render of the video as it is now, started by the factory itself once the master
    timeline passes. No tap. Called by heal.run right after `ready` has passed for exactly this state. The go is
    written down like a tap (READY.ok's fingerprint, by "system", used at once), so nothing starts a second render
    of the same state, and a retry of this very render is known as his (heal.render_retry). Returns the render
    job's id, or None when there is nothing to start (ready has not passed for this state, a render of it was
    already made or is under way, or the voice is a stand in: a test render is started by hand)."""
    from . import jobs

    p = pipeline.project(slug)
    cur = current(slug, "render")
    if "fingerprint" not in cur:
        return None
    data = _load(p)
    data["render"] = {"fingerprint": cur["fingerprint"], "at": db.now(), "by": "system", "what": cur["what"]}
    data.pop("render_pending", None)  # a yes that waited on a small draft from before 2.86: nothing waits on it now
    _save(p, data)
    jid = jobs.enqueue(slug, "render", who="system")
    use(slug, "render", f"render job {jid}, started by the factory once the master timeline passed")
    db.audit(p["id"], "system", "render_started_by_factory", {"job": jid, "fingerprint": cur["fingerprint"]})
    return jid


# ---------------------------------------------------------------- 3.04: his cut approval is his go to upload
#
# Owner, 2026-11-14: "After I approve all the pictures, you can move forward 100% and then render the video, and
# then I will approve the cut of the video. After I approve, you just upload. That's the go."
#
# The moment HE approves the cut with his own tap, that tap is written down as his go to upload that exact cut
# (upload_go, key "upload_go" beside the other taps, in the database). The factory then does what took him three
# more taps until 3.03, by itself: when the upload pack passes every check it builds the pack, marks it approved
# under his go, and starts ONE upload job, PRIVATE and SCHEDULED for the planned day, exactly as his Approve the
# upload tap did (the same pack checks, the same fingerprint of pack and day, the same schedule rules, the same
# job with the same check_job). The go is used once: a second tap, a second look by the minute check or a second
# process starts nothing. A cut approval recorded as Claude's gives no go. Any check that fails before the upload
# stops it with a card that says the step, the reason and what to do (upload_go_state "stopped").
UPLOAD_GO = "upload_go"
PACK_STEP_WAIT = 90  # minutes the upload waits for the step that writes the pack's words
GO_FROM = "his cut approval tap"


def _go_lock():
    from . import config, countfile

    return countfile.locked(config.DATA_DIR / "upload_go.json")


def upload_go(slug: str, who: str) -> dict | None:
    """Write down that his cut approval tap is his go to upload this exact cut. None (and nothing written) when
    the tap is not the owner's own, or no cut is approved. A second tap on the same cut is the same go."""
    from . import picapproval, publish

    if not picapproval.is_owner(who):
        return None
    p = pipeline.project(slug)
    cut = publish.approved_render(p)
    if not cut:
        return None
    with _go_lock():
        data = _load(p)
        go = data.get(UPLOAD_GO) or {}
        if go.get("render") == cut["id"]:
            return go
        go = {"render": cut["id"], "at": db.now(), "by": who, "from": GO_FROM}
        data[UPLOAD_GO] = go
        _save(p, data)
    db.audit(p["id"], who, "upload_go_from_cut_approval", {"render": cut["id"], "by": who})
    return go


def upload_go_state(slug: str) -> dict:
    """{"go": his cut approval is his go for the approved cut, "standing": it has not started its upload yet,
    "stopped": why a check holds it (or ""), "job": the upload job it started, "by", "at"}. Read only."""
    from . import publish

    def ask() -> dict:
        out = {"go": False, "standing": False, "stopped": "", "job": None, "by": "", "at": ""}
        try:
            p = pipeline.project(slug)
            go = _load(p).get(UPLOAD_GO) or {}
            if not go:
                return out  # most videos: no go was ever given, so the cut is not asked for
            cut = publish.approved_render(p)
        except (KeyError, OSError, ValueError):
            return out
        if not cut or go.get("render") != cut["id"]:
            return out
        return {"go": True, "standing": not go.get("used"),
                "stopped": str((go.get("stopped") or {}).get("why") or ""), "job": go.get("job"),
                "by": go.get("by", ""), "at": go.get("at", "")}  # fmt: skip

    return db.kept("upload_go_state", slug, ask, dict)  # once inside one read of the board or the dashboard


def _go_stopped(p: dict, why: str) -> None:
    """A check holds the upload: written down once for each reason, for the card."""
    why = " ".join(str(why).split())[:400]
    with _go_lock():
        data = _load(p)
        go = data.get(UPLOAD_GO) or {}
        if not go or (go.get("stopped") or {}).get("why") == why:
            return
        go["stopped"] = {"why": why, "at": db.now()}
        data[UPLOAD_GO] = go
        _save(p, data)
    db.audit(p["id"], "system", "upload_stopped_before_start", {"why": why})
    db.changed(p["id"])


def auto_upload(slug: str, log=lambda _: None) -> int | None:
    """Start the one upload his cut approval is the go for, when everything before it passes. Returns the upload
    job's id when it was started now, else None (no go, already used, the pack step is still working, or a check
    holds it: then the reason is on the card). Uploads only ever PRIVATE with a publish time (factory.youtube)."""
    from . import jobs, publish, taps, youtube

    p = pipeline.project(slug)
    st = upload_go_state(slug)
    if not st["go"] or not st["standing"]:
        return None
    if db.one("SELECT 1 FROM jobs WHERE project_id=? AND kind='upload' AND status IN ('queued','running')", (p["id"],)):
        return None
    if youtube.status(p)["on_youtube"]:
        with _go_lock():  # it is on YouTube already (uploaded another way): the go has nothing left to start
            data = _load(p)
            data[UPLOAD_GO].update(used=db.now(), note="the video was already on YouTube")
            _save(p, data)
        return None
    if any(r.get("slug") == slug and taps._age(r.get("at", "")) < PACK_STEP_WAIT * 60
           for who in ("claude", "brain") for r in taps.pending(who)):  # fmt: skip
        # the upload pack step is still working on the description: look again when it is done. A step that was
        # never closed does not hold the upload for ever: after PACK_STEP_WAIT minutes the checks below decide.
        return None
    try:
        c = publish.card(slug)
        if c.get("newer_cut"):
            return None  # a new render is coming: it needs his approval, which is a new go
        if not c["ready"]:
            _go_stopped(p, c["next"]["text"])
            return None
        if not c["pack"]["fresh"]:
            publish.build_pack(slug)
            log(f"{slug}: the upload pack was made")
            c = publish.card(slug)
        if not c["pack_approved"]:
            publish.approve_pack(slug)
            db.audit(p["id"], st["by"] or "owner", "pack_approved_by_cut_approval", {"from": GO_FROM})
        cur = current(slug, "upload")
    except (ValueError, OSError, KeyError) as e:
        _go_stopped(p, str(e))
        return None
    if "fingerprint" not in cur:
        _go_stopped(p, cur.get("why") or "the upload plan is not ready")
        return None
    with _go_lock():
        data = _load(p)
        go = data.get(UPLOAD_GO) or {}
        if not go or go.get("used"):
            return None  # another process started it a moment ago
        at = db.now()
        data["upload"] = {"fingerprint": cur["fingerprint"], "at": at, "by": go.get("by") or "owner",
                          "what": cur["what"], "from": GO_FROM}  # fmt: skip
        go.update(used=at, fingerprint=cur["fingerprint"])
        go.pop("stopped", None)
        data[UPLOAD_GO] = go
        _save(p, data)
        # the job carries the tap it belongs to, as the Approve the upload tap's job does (check_job)
        jid = jobs.enqueue(slug, "upload", {"tap_at": at, "fingerprint": cur["fingerprint"], "from": "cut_approval"},
                           who=go.get("by") or "owner")  # fmt: skip
        data = _load(p)
        data[UPLOAD_GO]["job"] = jid
        _save(p, data)
    use(slug, "upload", job_note(jid))
    db.audit(p["id"], go.get("by") or "owner", "upload_started_by_cut_approval",
             {"job": jid, "fingerprint": cur["fingerprint"], "what": cur["what"], "from": GO_FROM})  # fmt: skip
    _tell(slug, "upload_approved", f"{cur['what']} (your cut approval was your go)")
    log(f"{slug}: upload job {jid} started on his cut approval: {cur['what']}")
    return jid


def upload_sweep(log=print) -> list[str]:
    """The minute check: every video whose cut he approved with his own tap gets its one upload started as soon as
    its pack passes."""
    from . import cleanup

    out = []
    # one question to the database for all videos: which of them have a go written down at all
    have = {r["project_id"] for r in db.rows(
        "SELECT project_id FROM owner_state WHERE key='approvals' AND value LIKE ?", (f'%"{UPLOAD_GO}"%',))}  # fmt: skip
    if not have:
        return out
    for p in cleanup.live_projects():
        if p["id"] not in have:
            continue
        try:
            go = _load(p).get(UPLOAD_GO) or {}
            if not go or go.get("used"):
                continue
            if auto_upload(p["slug"], log):
                out.append(p["slug"])
        except Exception as e:  # noqa: BLE001 - one video never stops the minute for the others
            log(f"{p['slug']}: the upload could not be started: {e}")
    return out


def withdraw(slug: str, kind: str, who: str = "owner") -> dict:
    """The Undo after the tap, while Brain has not used it."""
    p = pipeline.project(slug)
    data = _load(p)
    tap = data.get(kind) or {}
    if tap and not tap.get("used"):
        data.pop(kind, None)
        _save(p, data)
        db.audit(p["id"], who, f"{kind}_withdrawn", {})
        _tell(slug, f"{kind}_withdrawn", "")
    return state(slug, kind)


def require(slug: str, kind: str) -> dict:
    """For `--approved`: the owner's tap for exactly the current state, not used yet. Raises otherwise."""
    st = state(slug, kind)
    if st["status"] != "approved":
        why = st.get("why") or "the owner has not tapped it yet"
        if kind == "render":
            raise ValueError(
                f"no go for this render ({why}): the factory starts the render by itself once the master timeline "
                "passes"
            )
        raise ValueError(f"no owner approval for this {kind} in the app ({why}): {LABEL[kind]} is on Your turn")
    return st


def use(slug: str, kind: str, note: str = "") -> None:
    """Brain started what the tap approved: the tap is used and never counts again."""
    p = pipeline.project(slug)
    data = _load(p)
    if kind in data:
        data[kind].update(used=db.now(), note=note)
        _save(p, data)
        db.audit(p["id"], "brain", f"{kind}_approval_used", {"note": note})


def used_for_current_pack(slug: str) -> bool:
    """A retry after a tap was used: the video is up already and the tap covered this same pack."""
    from . import publish, youtube

    p = pipeline.project(slug)
    tap = _load(p).get("upload") or {}
    if not tap.get("used"):
        return False
    try:
        done = (youtube.plan(slug).get("done") or {}).get("video_id")
        fp = (publish.card(slug).get("pack") or {}).get("fingerprint")
    except (OSError, ValueError, KeyError):
        return False
    return bool(done and fp and (tap.get("fingerprint") or "").split("@")[0] == fp)


def _wake_rendering(slug: str, jid: int) -> None:
    from . import taps

    if taps.side() == "claude":  # 2.49: the render and its final check run as jobs; a worker step would do nothing
        return
    try:
        taps.wake(
            slug,
            f"The owner tapped Approve the render of {slug} in the app, and that started render job {jid} by itself: "
            "nothing to run. When it finishes, check it and send the 360p copy and the QA summary for review.",
            kind="check",
        )
    except Exception as e:  # noqa: BLE001 — a missed wake never stops the render; Brain also reads factory status
        db.audit(pipeline.project(slug)["id"], "system", "render_wake_failed", {"error": str(e)[:200]})


def _wake(slug: str, kind: str, who: str = "owner") -> None:
    from . import taps

    what = "tapped Make the look" if kind == "look" else f"approved the {kind}"
    if kind == "look":  # 3.06: the census and the sheets start now, as the factory's own job, beside the step
        try:
            from . import sheetjobs

            sheetjobs.start(slug)
        except Exception as e:  # noqa: BLE001 - the picture job starts it again when it finds sheets missing
            db.audit(pipeline.project(slug)["id"], "system", "sheets_start_failed", {"error": str(e)[:200]})
    text = (
        f"The voice of {slug} is in, so the factory makes the look by itself: the owner took the look step out of "
        "the app on 2026-11-07, with no tap and no review, and approves the scene pictures himself before the "
        f"render. Run: {COMMAND[kind].format(slug=slug)}"
        if kind == "look" and who == "system"
        else f"The owner {what} of {slug} in the app. That tap is the owner's own word for this step, its credits "
        f"included within the caps already set. Run: {COMMAND[kind].format(slug=slug)}"
    )
    try:
        taps.wake(
            slug,
            text,
            what="Making the pictures: style frames first" if kind == "look" else "",
            kind="look" if kind == "look" else "check",  # 2.60: render and upload run as jobs, never as a step
        )
    except Exception as e:  # noqa: BLE001 — a missed wake never undoes the owner's approval; Brain also reads it
        db.audit(pipeline.project(slug)["id"], "system", f"{kind}_wake_failed", {"error": str(e)[:200]})


def auto_look(slug: str) -> bool:
    """2.48: after the voice the look starts by itself (owner, 2026-11-07: no look step). True when it started now."""
    try:
        if state(slug, "look")["status"] != "waiting":
            return False
        approve(slug, "look", who="system")
        return True
    except (KeyError, OSError, ValueError):
        return False


def lock_look(slug: str) -> bool:
    """2.48: the look sets itself once its style frames and sheets are in (owner, 2026-11-07: "I don't need the
    looks"), so the scene pictures come next with no review. True when it was set now."""
    try:
        p = pipeline.project(slug)
        have, want = look_made(p)
        if not want or have < want:
            return False
        g1 = pipeline.latest_decision(p["id"], "G1")
        if g1 and g1["decision"] == "approve" and not pipeline.stale_approval(p["id"], g1):
            return False
        pipeline.record_approval(
            slug, "G1", "approve", "set by itself: the look has no review (owner, 2026-11-07)", who="system",
            quiet=True,
        )  # fmt: skip
    except (KeyError, OSError, ValueError):
        return False
    start_pictures(slug)
    return True


# off in tests of other things, whose made up videos set the look and bring their pictures in by hand (conftest);
# tests/test_guard_304b_look_step.py turns it on. On the Mac it is always on.
START_PICTURES = True


def start_pictures(slug: str) -> int | None:
    """3.04: the look is set (census, sheets and style frames are in and valid), so the factory starts its batch
    picture job, once. No worker step ever draws scene pictures. A job that already waits or runs is that job; a
    video whose sheets or voice are not ready yet is held inside the job itself and starts when they are
    (picturejobs). Never raises: the minute check starts the job anyway when this start is missed."""
    if not START_PICTURES:
        return None
    try:
        from . import picturejobs

        k = picturejobs.key(slug)
        if not k.startswith("pictures"):
            return None
        jid = picturejobs.start(slug, k)
        if jid:
            db.audit(pipeline.project(slug)["id"], "system", "pictures_started_by_factory", {"job": jid, "carry": k})
        return jid
    except Exception as e:  # noqa: BLE001 - the minute check starts it (taps.carry_on)
        try:
            db.audit(pipeline.project(slug)["id"], "system", "pictures_start_failed", {"error": str(e)[:200]})
        except Exception:  # noqa: BLE001, S110
            pass
        return None


def look_decided(slug: str, decision: str, reason: str = "") -> None:
    """The owner's Approve or Ask for changes on the look reaches Brain and Claude Duet, like every other tap
    (YKK, 2026-11-03: a look decision in the app never left the Mac)."""
    from . import taps

    _tell(slug, f"look_{'approved' if decision == 'approve' else 'changes'}", reason)
    if decision == "approve":
        # 3.04: no worker step draws scene pictures. The look is locked, so the factory starts its own batch
        # picture job (once), which attaches the sheets of everyone and everything in each picture.
        start_pictures(slug)
        return
    text = (
        f'The owner asked for changes on the look of {slug} in the app: "{reason}". Make the style frames '
        "again by that note and put them up for the owner's Approve the look. No scene pictures: the factory "
        "makes them by itself once the look is set."
    )
    try:
        taps.wake(slug, text, kind="look")
    except Exception as e:  # noqa: BLE001 — a missed wake never undoes the owner's decision
        db.audit(pipeline.project(slug)["id"], "system", "look_wake_failed", {"error": str(e)[:200]})


def _tell(slug: str, action: str, item: str) -> None:
    """Claude Duet hears of the owner's tap through the mailbox (owner, 2026-11-02)."""
    from . import taps

    taps.tell(slug, action, item)
