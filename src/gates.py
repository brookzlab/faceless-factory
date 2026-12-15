"""The gate map: what is checked before each costly step (2.82).

The owner, 2026-11-11: "We have to check everything before we start assembling things or editing things. For
example, check the image or check the text before we do the voiceover and spend money. Check the volume before we
put it to render. All those things should be checked before the actual live thing ... not so many that they create
a bottleneck, but just to make sure that we don't keep making those mistakes and then have to render twice or spend
even more money or even more tokens."

One table, MAP. For each costly step (the voice, a round of pictures, the master timeline that everything is
assembled from, the render, the final check, the upload) it lists every check that must pass BEFORE that step runs.
Each check says

* cost    "cheap" (text, numbers, files, levels read from the plan) or "heavy" (it looks at pictures or sound),
* reads   what it needs to exist (the script, the voice, the sheets, the pictures, the timing, the sounds, ...),
* heals   who puts a failing row right (HEALERS), so a row is never handed to a step that cannot fix it,
* words   the row in the owner's words, for his cards,
* after   only for a check that reads what a step makes (the checked master timeline, the render file): why it
          cannot be known sooner.

The rule the guard test holds (tests/test_gates_282.py): a check sits in the gate of the EARLIEST costly step
whose inputs it reads. So nothing that could have been known before a costly step is first looked at after it.
Heavy checks are only where their input first exists; everything else is cheap, so a gate never becomes the
bottleneck.

Adding a check is one line in MAP (and its row must come out of one of the producers in RUNS).

    python -m factory gates                  the map in plain words
    python -m factory gates --video <ep>     the same, with what fails for this video now
"""

from __future__ import annotations

from dataclasses import dataclass

# The costly steps, in the order a video meets them, and what exists before each one starts.
STEPS = (
    ("voice", "the voiceover (it spends voice characters)", ("package", "script")),
    ("pictures", "a round of scene pictures (it spends pictures)", ("package", "script", "voice", "sheets")),
    ("timeline", "the master timeline passes (nothing is assembled or rendered before it does)",
     ("package", "script", "voice", "sheets", "timing", "pictures", "sounds")),
    ("render", "the one full quality render",
     ("package", "script", "voice", "sheets", "timing", "pictures", "sounds", "timeline")),
    ("final_check", "the final check of the render",
     ("package", "script", "voice", "sheets", "timing", "pictures", "sounds", "timeline", "render")),
    ("upload", "the upload to YouTube",
     ("package", "script", "voice", "sheets", "timing", "pictures", "sounds", "timeline", "render", "final_check",
      "pack")),
)  # fmt: skip
ORDER = tuple(k for k, _, _ in STEPS)
HAS = {k: set(has) for k, _, has in STEPS}
STEP_WORDS = {k: w for k, w, _ in STEPS}
MADE_BY_A_STEP = {"timeline", "render", "final_check"}  # inputs that only exist once that step has run

# 2.86 (owner, 2026-11-12: "I don't think it's necessary to have the low-quality proof ... go straight to the full
# render"): the master timeline (factory.timeline, assembly/timeline.json) is a step of its own, between Sound and
# music and Assembly. It costs nothing (no money, no voice, no tap). Every row of MAP["timeline"] is evaluated on it
# and marked at its exact second (timeline.check), the factory heals what it can and builds it again, and when
# nothing fails the video is put together from that file and rendered once, at full quality. Until 2.85 this gate
# was named for the small draft that was built and watched before the render; that draft is no longer made.
VIEWS: dict = {}

# Who puts a failing row right, in plain words. "factory" kinds need no worker step and none of his taps.
HEALERS = {
    "pictures": "the picture job remakes the shot, up to 5 tries, then it comes to you as a picture row",
    "look": "a look step makes the missing sheet",
    "sound": "the factory sets its own sound plan right (levels, a cue past the last word, music under the voice)",
    "sounds_in": "the sound step brings the missing file in",
    "shots": "the factory joins a picture that is on screen too short with the one beside it",
    "cards": "the factory takes the word card that is in the way off",
    "align": "the factory times the scenes from the voice again",
    "proof": "an edit step sets the word times or the camera moves right",
    "story": "a story step has the story read",
    "script": "a script step, before the voice is made",
    "owner": "your own tap",
    "factory": "the factory does it by itself in the normal run",
    "none": "nothing on the Mac can fix this by itself",
    # 2.84, the cross model checks (factory.audits): who puts right what the other model found
    "package": "a titles and thumbnails step remakes what the check found",
    "pack": "an upload pack step rewrites what the check found",
    "checker": "the factory has the other model check it; when that model is at its plan limit the check waits",
}
FACTORY_HEALS = ("pictures", "sound", "shots", "cards", "align", "factory", "sounds_in", "story")


@dataclass(frozen=True)
class Check:
    name: str  # the row's own name (qa._r "check", or a final check row's "name")
    cost: str  # "cheap" or "heavy"
    reads: tuple[str, ...]
    heals: str
    words: str
    after: str = ""  # why it cannot be known before the step that makes what it reads
    warns: bool = False  # a row that only ever warns: it informs and never blocks


def C(name, cost, reads, heals, words, after="", warns=False) -> Check:
    return Check(name, cost, tuple(reads.split()), heals, words, after, warns)


# fmt: off
MAP: dict[str, tuple[Check, ...]] = {
    # ------------------------------------------------------------------ before the voice spends characters
    "voice": (
        C("package", "cheap", "package", "owner", "the titles and thumbnails still wait for your OK"),
        C("fact_check", "cheap", "script", "script", "the facts in the script are not checked and signed yet"),
        C("fact_wording", "cheap", "script", "script", "a line in the script claims more than its source", warns=True),
        C("clean_narration", "cheap", "script", "script", "the voice script still has stage notes in it"),
        C("numbers_on_screen", "cheap", "script", "script", "a number in the script would show garbled on screen"),
        C("captions_vs_script", "cheap", "script", "script", "a caption would not match what the script says"),
        C("originality", "cheap", "script", "script", "the script reads close to another video", warns=True),
        # 3.62 (factory.sameness): a near copy stops for his Keep as it is or Redo, before a character is spent
        C("sameness_script", "cheap", "script", "owner", "the script is a near copy of another video on this channel"),
        C("script_sentences", "cheap", "script", "script", "a sentence in the script stops halfway"),
        # 2.80 (prevoice.voice_gate, the voice step's one callable): the script's questions, its length against the
        # voice cap, and the read of the script as a story by another AI, before a character is spent
        C("script_questions", "cheap", "script", "script", "a question the script asks never gets its answer"),
        C("voice_chars", "cheap", "script", "owner", "the script needs more voice characters than its cap allows"),
        C("script_read", "cheap", "script", "script", "the script has not been read from start to finish by a second AI yet"),
        # 2.84, cross model checks (factory.audits): the model that did not make the step checks it, one call each
        C("audit_topic", "cheap", "package", "package", "Codex found the topic is not a real story, or was made before"),
        C("audit_titles", "cheap", "package", "package", "Codex found a title that breaks the packaging rules"),
        C("audit_thumbnails", "cheap", "package", "package", "Claude found a thumbnail with wrong text or one that breaks the packaging rules"),
    ),
    # ------------------------------------------------------------------ before a round of pictures spends pictures
    "pictures": (
        C("look_approved", "cheap", "sheets", "factory", "the look is not set yet"),
        C("character_census", "cheap", "script sheets", "look", "the list of who is in the video is missing"),
        C("character_sheet", "cheap", "script sheets", "look", "a person who comes back has no character sheet"),
        C("hero_sheet", "cheap", "script sheets", "look", "an object that comes back has no reference picture"),
        C("prompts", "cheap", "script sheets", "script", "some picture descriptions are missing", warns=True),
        C("likeness_on", "cheap", "sheets", "none", "the face check is switched off"),
        C("history", "cheap", "script sheets", "look", "two people who never met are in the same shot, or someone is shown after their death"),
        # the voice against the script, before a picture is spent on a voice that lost a line
        C("narration_present", "cheap", "voice", "none", "there is no voice yet"),
        C("voice_words", "heavy", "script voice", "script", "the voice does not say the same words as the script"),
        # 2.84: the voice is the locked grandpa voice with its settings unchanged (code), the take says the script
        # (Codex, on the transcript), and the character sheets fit the story (Claude, one contact sheet)
        C("voice_settings", "cheap", "voice", "none", "the voice or its settings are not the locked ones"),
        C("audit_voice", "cheap", "script voice", "owner", "Codex found a sentence the voice lost or changed"),
        C("audit_sheets", "cheap", "script sheets", "look", "Claude found a character sheet at the wrong age or era, or two people who look alike"),
    ),
    # ------------------------------------------------------------------ on the master timeline, before anything is
    # assembled or rendered
    "timeline": (
        # the voice against the script, and the story
        C("voice_timing", "cheap", "voice timing", "proof", "the word times do not line up with the voice"),
        C("story_read", "cheap", "script voice", "story", "the story has not been read from start to finish by a second AI yet",
          after="it reads what the voice really says and is handed on as its own step right before the master timeline"),
        # the timing
        C("timing_aligned", "cheap", "voice timing", "align", "some scenes are not timed to the voice yet"),
        C("timing_method", "cheap", "voice timing", "align", "some scenes were not timed from the voice itself"),
        C("timing_length", "cheap", "timing", "shots", "a scene is on screen for under a second"),
        C("timing_duration", "cheap", "voice timing", "align", "the timing and the voice are not the same length"),
        C("scene_id_match", "cheap", "pictures", "none", "a picture file names a scene that does not exist"),
        # the pictures, to the final standard (factory.standard): heavy, and here because here they first all exist
        C("image_present", "cheap", "pictures", "pictures", "a scene has no picture"),
        C("image_readable", "cheap", "pictures", "pictures", "a picture file cannot be read"),
        C("image_blank", "cheap", "pictures", "pictures", "a picture is blank"),
        C("image_resolution", "cheap", "pictures", "pictures", "a picture is too small"),
        C("image_ok", "cheap", "pictures", "pictures", "the picture files are fine", warns=True),
        C("framing_aspect", "cheap", "pictures", "pictures", "a picture is not wide screen", warns=True),
        C("framing_focal", "cheap", "pictures", "pictures", "a picture's subject sits at the edge", warns=True),
        C("shots_cleared", "cheap", "pictures", "pictures", "some pictures have not passed the picture check yet"),
        C("anatomy_gate", "heavy", "pictures sheets", "pictures", "hands, faces or objects are wrong in some pictures"),
        C("character_likeness", "heavy", "pictures sheets", "pictures", "a person does not look like their character sheet in some pictures"),
        C("duplicate_picture", "heavy", "pictures", "pictures", "two shots show the same picture"),
        # 3.62 (factory.sameness): the title, the thumbnail, the picture files and their descriptions against the
        # channel's recent videos, read from the database once the pictures are in
        C("sameness_look", "cheap", "package pictures", "owner", "the look is a near copy of another video on this channel"),
        C("no_repeat_across_cuts", "heavy", "pictures timing", "pictures", "a cut shows the same picture on both sides"),
        C("end_screen", "heavy", "pictures timing", "pictures", "the closing shot leaves no room for the end screen card"),
        C("asset_hash", "cheap", "pictures", "none", "a picture file changed on disk after it was taken in"),
        C("gate_independence", "cheap", "pictures", "none", "one AI family did every picture look", warns=True),
        C("handedness_advisory", "cheap", "pictures", "none", "a note on left and right hands", warns=True),
        C("shared_picture_runs", "cheap", "pictures", "none", "lines that share one picture", warns=True),
        C("picture_pace", "cheap", "timing", "shots", "the pictures change too slowly or too fast", warns=True),
        # the timeline, with the final check's own numbers
        C("Very short shots", "cheap", "timing pictures", "shots", "some pictures are on screen for under 1.5 seconds"),
        C("Captions", "cheap", "script timing", "none", "the cut would have no captions"),
        C("Subtitles", "cheap", "script timing", "none", "some subtitles are too long", warns=True),
        C("Caption years", "cheap", "script timing", "none", "a year on screen is not in the script"),
        C("Caption safe area", "cheap", "script timing", "none", "the captions sit too close to the edge"),
        C("cards", "cheap", "script timing", "cards", "a date, place or chapter card does not show the right way"),
        C("text_cards", "cheap", "script timing pictures", "cards", "a word card repeats what its picture already shows"),
        C("flash_cuts", "cheap", "script timing", "cards", "a picture flashes by around a word card"),
        C("camera_motion", "cheap", "timing", "proof", "no shot has a camera move yet"),
        C("straight_moves", "cheap", "timing", "proof", "a camera move is not one straight line"),
        # the sound, from the plan and the files, before anything is mixed
        C("music_files", "cheap", "sounds", "sounds_in", "a music or sound file is missing"),
        C("music_gaps", "cheap", "sounds timing", "sounds_in", "part of the video has no music"),
        C("music_sound", "heavy", "sounds timing", "sounds_in", "the music goes silent in places"),
        C("audio_cue_index", "cheap", "sounds script", "none", "a sound effect points at a word that is not there"),
        C("audio_sfx_level", "cheap", "sounds timing", "sound", "a sound effect is too loud, too quiet or runs past the last word"),
        # 2.84: measured on the music as it will be mixed, when the master timeline is built (timeline.settle_music)
        C("music_under_voice", "heavy", "sounds timing", "sound", "the music comes too close to the voice"),
        # 2.86 (owner: "Check the volume before we put it to render"): the voice, the music and the effects mixed as
        # the render will mix them, sound only, measured with the final check's own limits (factory.premix)
        C("premix_loudness", "heavy", "sounds timing", "sound", "the whole mix is too loud or too quiet"),
        C("premix_peaks", "heavy", "sounds timing", "sound", "the whole mix peaks too high"),
        C("premix_silence", "heavy", "sounds timing", "sound", "the sound goes silent for seconds"),
        # 2.84: every picture's second look is really Claude's, and Codex reads the master timeline once
        C("audit_run2", "heavy", "pictures sheets", "checker", "some pictures had their second look made by Codex standing in for Claude"),
        C("audit_timeline", "cheap", "sounds timing pictures", "proof", "Codex found a sound, a card, a caption or a camera move on the timeline that breaks your rules"),
        C("preflight", "cheap", "pictures", "none", "the checks on the master timeline could not run"),
    ),
    # ------------------------------------------------------------------ before the one full quality render (the
    # assembly: the video is put together from the master timeline that just passed)
    "render": (
        C("owner_sample", "cheap", "pictures timeline", "owner", "the pictures still wait for your approval",
          after="3.04: your approval of all the pictures is asked for once every picture is cleared, and nothing after the pictures starts before it"),
        C("brain_review", "cheap", "pictures timeline", "factory", "the written review of the pictures is missing",
          after="written by the factory when every shot is cleared and you approved the pictures"),
        C("ready_lock", "cheap", "timeline", "factory", "the pictures, the voice or the sounds changed after the last full check",
          after="it vouches for exactly what the master timeline was checked on"),
        C("timeline_match", "cheap", "timeline", "factory", "the video would not be put together from the master timeline as it is now",
          after="it compares what is about to be assembled with the master timeline on file; the render is built from that same file"),
        C("test_render", "cheap", "timeline", "none", "the voice is only a stand in, not the real voice", warns=True,
          after="it only marks a render with a stand in voice as a test"),
    ),
    # ------------------------------------------------------------------ before the final check job reads the render
    "final_check": (
        C("export_exists", "cheap", "render", "none", "the render made no file", after="it is the render's own file"),
        C("export_video_spec", "cheap", "render", "none", "the render's picture format is off", after="it is the render's own file"),
        C("export_audio_spec", "cheap", "render", "none", "the render's sound format is off", after="it is the render's own file"),
        C("audio_loudness", "heavy", "render", "none", "the render is too loud or too quiet",
          after="the render's own file is measured once more; the same mix is measured first, before the render, "
                "on the master timeline (premix_loudness, premix_peaks, premix_silence)"),
        C("audio_true_peak", "heavy", "render", "none", "the render peaks too high",
          after="a property of the finished mix, so it is measured on the render's own file"),
        C("black_frames", "heavy", "render", "none", "the render shows black where it should not",
          after="only the drawn frames can show it"),
        C("clean_cuts", "heavy", "render", "none", "a cut in the render is not clean",
          after="only the drawn frames can show it; the planned cuts are checked before (no_repeat_across_cuts)"),
        C("audit_render", "heavy", "render", "proof", "Claude watched the render and found a frame, a card, a caption or a sound that is wrong",
          after="it is a look at the render's own frames against the master timeline, once, before you watch it"),
    ),
    # ------------------------------------------------------------------ before the upload
    "upload": (
        C("Loudness", "cheap", "final_check", "none", "the cut is too loud or too quiet",
          after="the final check's own row on the render"),
        C("Peaks", "cheap", "final_check", "none", "the cut peaks too high",
          after="the final check's own row on the render"),
        C("Black or frozen frames", "heavy", "final_check", "none", "the cut shows black or a frozen picture",
          after="only the drawn frames can show it"),
        C("Silence gaps", "cheap", "final_check", "none", "the cut goes silent",
          after="the final check's own row on the render; music with no gap is checked first on the master timeline (music_gaps)"),
        C("Hands & faces", "cheap", "final_check", "owner", "the shots with hands and faces wait for your look",
          after="your own look at the finished cut"),
        C("Format", "cheap", "final_check", "none", "the file is not 1080p, 30 frames, 48 kHz stereo",
          after="it is the render's own file"),
        C("audit_pack", "cheap", "pack", "pack", "Codex found chapters, kids setting or sources in the upload pack that are wrong"),
        C("pack_approved", "cheap", "pack", "owner", "the upload pack waits for your Approve"),
        C("made_for_kids", "cheap", "pack", "factory", "Made for kids is not answered in the channel file"),
        C("planned_time", "cheap", "pack", "factory", "the planned upload time has passed"),
    ),
}
# fmt: on

# Rows that share a name with a gate row because the same rule is read again later on the finished file. They are
# listed so the guard test knows them; the first look is the gate's.
AGAIN = {
    "script_questions": "read again on the voice with the story read on the master timeline; first read before the voice",
    "Very short shots": "read again by the final check on the render's own timing; first read on the master timeline",
    "Subtitles": "read again by the final check on the render's own file; first read on the master timeline",
    "straight_moves": "read again on the drawn frames after the render; first read on the master timeline",
    "no_repeat_across_cuts": "read again on the drawn frames after the render; first read on the master timeline",
    "timeline_match": "read again by the render itself when it puts the video together; first read by `ready`",
}

# Row names of other lists that are not checks of a video's parts on the way to a costly step.
NOT_A_GATE = {
    "descriptions", "disclosure", "pace", "safety", "scripts", "thumbnails", "titles",  # the channel's safety look
}  # fmt: skip


def all_checks() -> dict[str, tuple[str, Check]]:
    """row name -> (the step whose gate it is in, the check)."""
    return {c.name: (step, c) for step in ORDER for c in MAP[step]}


def of(name: str) -> Check | None:
    got = all_checks().get(name)
    return got[1] if got else None


def route(name: str) -> str:
    """Who heals a failing row of this name ("none" for a row the map does not know)."""
    c = of(name)
    return c.heals if c else "none"


def words(name: str) -> str:
    c = of(name)
    return c.words if c else ""


def earliest(reads) -> str:
    """The first costly step by which everything in reads exists."""
    for step in ORDER:
        if set(reads) <= HAS[step]:
            return step
    raise ValueError(f"nothing has all of {sorted(reads)}")


# ---------------------------------------------------------------- running a gate


def _voice_rows(slug: str) -> list[dict]:
    """The voice step's gate. Its one callable is 2.80's prevoice.voice_gate (the text checks, the fact check's
    signature and the script read's signature, cheap ones first); the rows the map lists besides are added here."""
    from . import continuity, factcheck, package, pipeline, prevoice, qa

    p = pipeline.project(slug)
    out = list(prevoice.voice_gate(slug))
    if package.required(p):
        out.append(
            qa._r("package", "fail", "the owner has not OKed the titles and thumbnails")
            if package.waiting(p)
            else qa._r("package", "pass", "titles and thumbnails OKed by the owner")
        )
    out.append(factcheck.wording_row(slug))
    st = continuity.structure(pipeline.scenes(p["id"]))  # the script's own sentences, whole at every cut
    out.append(
        qa._r("script_sentences", "fail", "; ".join(st["broken"][:6]))
        if st["broken"]
        else qa._r("script_sentences", "pass", "whole sentences")
    )
    from . import sameness

    out.append(sameness.row(slug, "script"))  # 3.62
    from . import audits

    out += audits.rows(slug, ("topic", "titles", "thumbnails"))  # 2.84: checked by the other model
    have = set()
    return [r for r in out if not (r["check"] in have or have.add(r["check"]))]


def _picture_round_rows(slug: str) -> list[dict]:
    from . import anatomy, doctor, pipeline, qa

    p = pipeline.project(slug)
    root = pipeline.pdir(p)
    g1 = pipeline.latest_decision(p["id"], "G1")
    ok = bool(g1 and g1["decision"] == "approve" and not pipeline.stale_approval(p["id"], g1))
    out = [qa._r("look_approved", "pass" if ok else "fail", "the look is set" if ok else "the look is not set yet")]
    if not anatomy.has_census(root):
        out.append(qa._r("character_census", "fail", "no character census yet"))
    missing = anatomy.sheets_missing(slug)
    if missing:
        out.append(qa._r("character_sheet", "fail", f"no sheet yet for: {', '.join(missing)}"))
    out += doctor.hero_rows(slug)
    try:
        import json

        cen = json.loads((root / "characters/census.json").read_text())
    except (OSError, ValueError):
        cen = {}
    out += anatomy.history_rows(cen, pipeline.scenes(p["id"]))
    take = pipeline.active_take(p["id"])
    out.append(
        qa._r("narration_present", "pass", "the voice is in")
        if take
        else qa._r("narration_present", "fail", "no narration take imported")
    )
    if take and not take["is_placeholder"]:
        # the word for word check of the voice (free and local, once per take), before pictures are spent on a
        # voice that lost a line. A voice that could not be checked yet is a note here, never a stop.
        from . import continuity

        doctor.prepare(slug)
        for r in continuity.rows(slug):
            if r["check"] == "voice_words":
                unknown = r["status"] == "fail" and "not checked word for word yet" in r["detail"]
                out.append({**r, "status": "warn"} if unknown else r)
    from . import audits

    out += audits.voice_rows(slug)  # 2.84: the locked voice, unchanged
    out += audits.rows(slug, ("voice", "sheets"))
    return out


def _doctor_rows(slug: str) -> list[dict]:
    from . import doctor

    return doctor.checks(slug)


def _upload_rows(slug: str) -> list[dict]:
    from . import qa, youtube

    plan = youtube.plan(slug)
    probs = [str(x) for x in plan.get("problems") or []]

    def row(name, has):
        hit = next((x for x in probs if has in x), "")
        return qa._r(name, "fail" if hit else "pass", hit or "fine")

    from . import audits

    return [row("pack_approved", "upload pack is not approved"), row("made_for_kids", "made_for_kids"),
            row("planned_time", "planned time"), *audits.rows(slug, ("pack",))]  # fmt: skip


def _final_rows(slug: str) -> list[dict]:
    from . import audits

    return audits.rows(slug, ("render",))  # 2.86: Claude watches the render against the master timeline


# The function that produces a gate's rows. A check is found in its gate's rows by its name.
RUNS = {"voice": _voice_rows, "pictures": _picture_round_rows, "timeline": _doctor_rows, "render": _doctor_rows,
        "final_check": _final_rows, "upload": _upload_rows}  # fmt: skip


def rows(step: str, slug: str) -> list[dict]:
    """The rows of one gate for one video, now."""
    names = {c.name for c in MAP[step]}
    run = RUNS.get(step)
    return [r for r in (run(slug) if run else []) if r.get("check") in names]


def blockers(step: str, slug: str) -> list[dict]:
    return [r for r in rows(step, slug) if r.get("status") == "fail"]


def require(step: str, slug: str) -> None:
    """Refuse the costly step while its gate has a failing row. Each row is said with who puts it right."""
    from . import doctor, pipeline, ready

    if not ready.ENFORCE:  # the tests' made up videos; tests/test_gates_282.py turns it on
        return
    if step in ("voice", "pictures") and not doctor.strict(pipeline.project(slug)):
        return  # a video made before the first try plan keeps the rules it was made under
    bad = blockers(step, slug)
    if step == "voice":
        # The rows of 2.80's own gate are refused by 2.80's own rule right before this call (prevoice.require, through
        # factcheck.require), which knows when the story read of a real voice counts as the read of the script.
        # Here only the rows the map adds to that gate are refused, so the two never disagree.
        from . import prevoice

        theirs = {*prevoice.TEXT_CHECKS, "fact_check", "script_read"}
        bad = [r for r in bad if r["check"] not in theirs]
    if not bad:
        return
    lines = [f"{r['check']}: {r['detail']} ({HEALERS[route(r['check'])]})" for r in bad[:8]]
    raise ValueError(f"{len(bad)} checks fail before {STEP_WORDS[step]}; they are fixed first: " + " | ".join(lines))


def hand_on(slug: str, bad: list[dict], log=print) -> str:
    """Hand each failing row to who can fix it (factory.heal). One line on what was handed where."""
    from . import heal

    return heal.hand_on(slug, bad, log)


def text(slug: str = "") -> str:
    """The map in plain words: each costly step, then the checks before it."""
    out = []
    for step in ORDER:
        failing = {}
        if slug and step in RUNS:
            try:
                failing = {r["check"]: r["detail"] for r in blockers(step, slug)}
            except Exception as e:  # noqa: BLE001 - the map still prints for a video that cannot be read yet
                failing = {"": f"could not be read: {e}"}
        out.append(f"\nBefore {STEP_WORDS[step]}:")
        if step == "timeline":  # 2.84
            out.append("  Each row is read on the master timeline, marked at its exact second.")
        for c in MAP[step]:
            mark = "FAILS NOW  " if c.name in failing else ""
            note = " (a note only, never blocks)" if c.warns else ""
            late = f" Known only here because: {c.after}." if c.after else ""
            out.append(f"  {mark}[{c.cost}] {c.name}: {c.words}{note}. Fixed by: {HEALERS[c.heals]}.{late}")
    return "\n".join(out).strip()
