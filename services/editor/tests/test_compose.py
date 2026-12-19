import importlib
import json

from .conftest import make_words, write_cut


def setup(project, kept):
    import server.config as config
    importlib.reload(config)
    from server.workspace import Workspace
    ws = Workspace(config.settings, "demo")
    words = make_words()
    write_cut(ws.dir, words, kept)
    (ws.dir / "work").mkdir(exist_ok=True)
    return ws, words


def test_compose_resolves_anchors_graphics_and_chapters(project):
    from server.compose import compose
    kept = [0, 1, 2] + list(range(8, 31))
    ws, words = setup(project, kept)
    plan = {
        "layout": {"mode": "window", "full": [{"from": {"w": 0}, "to": {"phrase": "a video cutter.", "last": True}}]},
        "chapters": [
            {"title": "Intro card", "at": {"w": 0}},
            {"title": "Sync", "at": {"phrase": "First we sync"}},
            {"title": "Too close", "at": {"phrase": "Then we cut"}},
        ],
        "items": [
            {"type": "callout", "side": "right", "from": {"w": 13}, "to": {"w": 17},
             "lines": [{"text": "Sync first", "accent": True}, {"text": "by audio", "at": {"w": 16}}]},
            {"type": "scene-steps", "from": {"w": 13}, "to": {"w": 27}, "title": "Steps",
             "steps": [{"text": "Sync", "at": {"w": 13}}, {"text": "Cut", "at": {"phrase": "cut the retakes"}}]},
            {"type": "scene-image", "from": {"w": 18}, "to": {"w": 20}, "image": "missing"},
            {"type": "made-up", "from": {"w": 1}, "to": {"w": 2}},
            {"type": "stat", "from": {"w": 5}, "to": {"w": 9}, "value": "12", "suffix": "%", "label": "faster"},
        ],
    }
    result = compose(ws.dir, plan)
    motion = json.loads((ws.out / "motion.json").read_text())
    layout = json.loads((ws.out / "layout.json").read_text())
    assert result["mode"] == "window"
    assert layout["window"]["w"] == 0.66 and layout["card"]["x"] == 0.715
    assert len(layout["full"]) == 1 and layout["full"][0]["from"] == 0.0
    # Automatic items (the "Hi, I'm …" name tag) come from the words, not the plan.
    planned = [it for it in motion["items"] if not str(it.get("id", "")).startswith("auto-")]
    assert [it["type"] for it in planned] == ["stat", "callout", "scene-steps"]
    stat = planned[0]
    # Word 5 was cut: the span starts at the next kept word (8).
    assert stat["from"]["w"] == 8 and stat["fullscreen"] is True and stat["value"] == 12.0
    callout = planned[1]
    assert callout["lines"][1]["at"] == {"w": 16, "pad": 0.0}
    steps = planned[2]
    assert steps["steps"][1]["at"]["w"] == 21
    assert [c["title"] for c in motion["chapters"]] == ["Sync"]
    joined = " ".join(result["warnings"])
    assert "very start" in joined and "within 10 s" in joined and "made-up" in joined and "missing" in joined


def test_full_mode_covers_the_whole_cut(project):
    from server.compose import compose
    ws, _ = setup(project, list(range(0, 31)))
    compose(ws.dir, {"layout": {"mode": "full"}})
    layout = json.loads((ws.out / "layout.json").read_text())
    assert "window" not in layout
    assert layout["full"][0]["from"] == 0.0 and layout["full"][0]["to"] > 10


def test_visual_outputs_are_merged(project):
    from server.compose import compose
    ws, _ = setup(project, list(range(0, 31)))
    (ws.work / "cam2").mkdir(parents=True)
    (ws.work / "cam2/shots.json").write_text(json.dumps([
        {"from": 1, "to": 3, "x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5, "acts": 3},
        {"from": 5, "to": 7, "x": 0.2, "y": 0.2, "w": 0.5, "h": 0.5, "acts": 1},
    ]))
    (ws.work / "face_card.json").write_text(json.dumps({"faceX": 0.4, "top": 0.1, "zoom": 1.3, "x": 0.9}))
    (ws.dir / "privacy_tracks.json").write_text(json.dumps([{"a": 1, "b": 2, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.05}]))
    compose(ws.dir, {"layout": {"mode": "window"}, "visuals": {"dropShots": [1]}})
    layout = json.loads((ws.out / "layout.json").read_text())
    assert layout["cam"] == [{"from": 1, "to": 3, "x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}]
    assert layout["card"]["faceX"] == 0.4 and layout["card"]["x"] == 0.715  # face framing, not the box
    assert layout["blurs"][0]["from"] == 1 and layout["blurs"][0]["to"] == 2


def test_theme_env_only_passes_valid_values():
    from server.compose import theme_env
    assert theme_env({"accent": "#FF0000", "accent2": "red", "font": "outfit"}) == {
        "REMOTION_ACCENT": "#FF0000", "REMOTION_FONT": "outfit"}
    assert theme_env({"font": "comic-sans"}) == {}


def test_any_google_font_family_reaches_the_renderer():
    from server.catalog import valid_font
    from server.compose import theme_env
    assert theme_env({"font": "outfit"})["REMOTION_FONT"] == "outfit"
    assert theme_env({"font": "  Bebas   Neue "})["REMOTION_FONT"] == "Bebas Neue"
    assert "REMOTION_FONT" not in theme_env({"font": "Evil\"; url(x)"})
    assert valid_font("") is None and valid_font(3) is None


def test_brolls_share_their_range_across_clips_and_hash_their_inputs(project, tmp_path):
    import shutil
    import subprocess

    import pytest
    if not shutil.which("ffprobe"):
        pytest.skip("needs ffmpeg")
    from server.compose import compose
    kept = list(range(0, 31))
    ws, words = setup(project, kept)
    clip = project["media"] / "broll.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=4", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", str(clip)], check=True)
    plan = {
        "layout": {"mode": "full"},
        "brolls": [
            {"id": "B1", "style": "inset", "from": {"w": 8}, "to": {"w": 17}, "clips": [{"clip": "c1"}, {"clip": "c1", "start": 99}]},
            {"id": "B2", "style": "sideways", "from": {"w": 12}, "to": {"w": 14}, "clips": ["c1"]},
            {"id": "B3", "from": {"w": 20}, "to": {"w": 27}, "clips": ["nope"]},
            {"id": "B4", "from": {"w": 21}, "to": {"w": 27}, "clips": ["c1"], "note": "hide the retakes"},
        ],
    }
    result = compose(ws.dir, plan, broll_clips={"c1": clip})
    layout = json.loads((ws.out / "layout.json").read_text())
    jobs = json.loads((ws.out / "broll_jobs.json").read_text())
    pieces = layout["brolls"]
    assert [p["group"] for p in pieces] == ["B1", "B1", "B4"] and result["brolls"] == 2
    assert pieces[0]["style"] == "inset" and pieces[0]["first"] and not pieces[0]["last"] and pieces[1]["last"]
    assert pieces[0]["to"] == pieces[1]["from"], "clips of one request share its range back to back"
    assert pieces[2]["style"] == "cover" and pieces[2]["note"] == "hide the retakes"
    assert pieces[0]["aspect"] == round(320 / 180, 4)
    assert len(jobs) == 3 and all(j["dst"].startswith("media/broll/") for j in jobs)
    slot = jobs[1]["duration"]
    assert jobs[1]["start"] == round(max(0.0, 4 - slot), 3), "a start past the end is clamped"
    assert jobs[0]["dst"] != jobs[1]["dst"]
    joined = " ".join(result["warnings"])
    assert "overlaps" in joined and "'nope' was not provided" in joined

    # A paced sequence: each clip's `length` sets its share of the range.
    plan["brolls"] = [{"id": "B1", "from": {"w": 8}, "to": {"w": 17}, "clips": [{"clip": "c1", "length": 1}, {"clip": "c1", "length": 3}]}]
    compose(ws.dir, plan, broll_clips={"c1": clip})
    a, b = json.loads((ws.out / "layout.json").read_text())["brolls"]
    assert abs((b["to"] - b["from"]) - 3 * (a["to"] - a["from"])) < 0.01 and a["to"] == b["from"]

    # A trimmed clip: shown from its in point, never past its out point (the prep holds the last frame).
    plan["brolls"] = [{"id": "B1", "from": {"w": 8}, "to": {"w": 17}, "clips": [{"clip": "c1", "start": 1, "end": 2}]}]
    compose(ws.dir, plan, broll_clips={"c1": clip})
    job, = json.loads((ws.out / "broll_jobs.json").read_text())
    assert job["end"] == 2 and job["start"] == 1

    # Graphics behind a b-roll are not drawn and make no sound; one partly behind it plays only where it is seen.
    from server.compose import drop_hidden_items

    class Items:
        items = [{"id": "in", "from": 2.5, "to": 4.0, "sfx": [{"at": 2.5}]}, {"id": "out", "from": 8.0, "to": 9.0},
                 {"id": "part", "from": 4.0, "to": 8.0, "sfx": [{"at": 4.0}, {"at": 7.0}]}, {"id": "brief", "from": 1.0, "to": 4.0}]
        _resolve_t = staticmethod(float)
    assert drop_hidden_items(Items, [{"from": 2.0, "to": 3.0}, {"from": 3.0, "to": 5.0}]) == ["in", "brief"]
    assert Items.items == [{"id": "out", "from": 8.0, "to": 9.0}, {"id": "part", "from": 5.0, "to": 8.0, "sfx": [{"at": 7.0}]}]

    # Music under a b-roll: plays over exactly its range, with the spoken stretches to lower it under.
    track = tmp_path / "reel.wav"
    track.write_bytes(b"x")
    plan["brolls"][0]["music"] = "reel.wav"
    compose(ws.dir, plan, broll_clips={"c1": clip}, broll_music={"reel.wav": track})
    layout = json.loads((ws.out / "layout.json").read_text())
    sound, = layout["audioClips"]
    assert (sound["from"], sound["to"]) == (layout["brolls"][0]["from"], layout["brolls"][0]["to"])
    music = json.loads((ws.out / "broll_jobs.json").read_text())[1]
    assert music["dst"] == sound["src"] and music["speech"] and music["duration"] > 0
    assert any("was not found" in w for w in compose(ws.dir, plan, broll_clips={"c1": clip})["warnings"])
    assert json.loads((ws.out / "layout.json").read_text())["audioClips"] == []


LIBRARY = {name: {"duration": 0.5, "peak_at": 0.3} for name in (
    "tech-whoosh-in", "tech-whoosh-out", "tech-transition", "tech-pop", "tech-chirp", "tech-click", "tech-bell",
    "tech-blip", "tech-hit")}


def test_lists_questions_tallies_and_subscribe_get_anchors_and_techy_sounds(project):
    from server.compose import compose
    ws, words = setup(project, list(range(len(make_words()))))
    plan = {
        "layout": {"mode": "full"},
        "chapters": [{"title": "Cutting", "at": {"phrase": "Then we cut"}}],
        "items": [
            {"id": "L", "type": "popup-list", "from": {"w": 13}, "to": {"w": 27}, "icon": "check",
             "items": [{"text": "Sync", "at": {"w": 16}}, "Cut", {"text": "Render", "at": {"phrase": "render the draft"}}]},
            {"id": "Q", "type": "question", "from": {"w": 3}, "to": {"w": 6}, "text": "Would you build one?", "answers": ["Yes", "No", ""]},
            {"id": "T", "type": "tally", "from": {"w": 7}, "to": {"w": 9}, "counters": [{"label": "For", "value": 2, "from": 1}, {"label": "bad"}]},
            {"id": "S", "type": "subscribe", "from": {"w": 30}, "to": {"w": 30}, "label": "Suscribirse"},
            {"id": "B", "type": "scene-board", "from": {"w": 10}, "to": {"w": 20},
             "columns": [{"title": "Pros", "items": [{"text": "fast", "at": {"w": 11}}]}, {"title": "Cons", "items": ["loud"]}]},
            {"id": "X", "type": "popup-list", "from": {"w": 1}, "to": {"w": 2}, "items": ["only one"]},
        ],
    }
    result = compose(ws.dir, plan, sfx_library=LIBRARY)
    motion = json.loads((ws.out / "motion.json").read_text())
    items = {it["id"]: it for it in motion["items"]}
    assert "X" not in items and any("at least 2 items" in w for w in result["warnings"])
    assert [e["text"] for e in items["L"]["items"]] == ["Sync", "Cut", "Render"]
    assert items["L"]["items"][0]["at"]["w"] == 16 and "at" not in items["L"]["items"][1]
    assert [s["name"] for s in items["L"]["sfx"]].count("tech-pop") == 2
    assert items["Q"]["answers"] == ["Yes", "No"] and [s["name"] for s in items["Q"]["sfx"]] == ["tech-chirp"]
    assert items["T"]["counters"] == [{"label": "For", "value": 2, "from": 1}]
    assert "tech-hit" in [s["name"] for s in items["T"]["sfx"]], "a changed count lands with a hit"
    assert [s["name"] for s in items["S"]["sfx"]] == ["tech-whoosh-in", "tech-click", "tech-bell"]
    assert items["S"]["to"]["pad"] == 3.0, "subscribe lasts long enough for the click and the bell"
    assert items["B"]["columns"][1]["items"] == [{"text": "loud"}]
    assert items["B"]["sfx"][0]["name"] == "tech-transition"
    assert motion["chapterSfx"] == "tech-transition"
    assert motion["sfxVolume"] == 0.12, "no camera audio to measure: the default level"

    # Sounds can be switched off, or chosen per item.
    plan["sfx"] = {"auto": False}
    plan["items"][1]["sfx"] = [{"name": "tech-pop", "at": {"w": 3}}]
    compose(ws.dir, plan, sfx_library=LIBRARY)
    motion = json.loads((ws.out / "motion.json").read_text())
    items = {it["id"]: it for it in motion["items"]}
    assert "sfx" not in items["L"] and [s["name"] for s in items["Q"]["sfx"]] == ["tech-pop"]
    assert "chapterSfx" not in motion


def test_sound_effects_follow_the_voice_level(project, tmp_path):
    import subprocess
    from server.compose import _sfx_volume_for
    ws, _ = setup(project, list(range(10)))
    for db, name in ((0, "loud"), (-20, "quiet")):
        out = ws.out / "talking_cut.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=220:duration=3",
                        "-af", f"volume={db}dB", "-c:a", "aac", str(out)], check=True)
        (ws.work / "voice_level.json").unlink(missing_ok=True)
        if name == "loud":
            loud = _sfx_volume_for(ws.dir)
        else:
            quiet = _sfx_volume_for(ws.dir)
    assert 8 < loud / quiet < 12, "20 dB quieter voice -> effects 20 dB quieter"


def test_channel_branding_reaches_the_renderer():
    from server.compose import theme_env
    env = theme_env({"channelName": "fixtSE", "channelLogo": "media/channel-logo.png"}, "vm-1")
    assert env["REMOTION_CHANNEL_NAME"] == "fixtSE"
    assert env["REMOTION_CHANNEL_LOGO"] == "vm-1/media/channel-logo.png"
    assert "REMOTION_CHANNEL_LOGO" not in theme_env({"channelLogo": "media/x.png"})


def test_member_credits_leave_out_the_hidden_names(project):
    from server.compose import compose
    ws, _ = setup(project, list(range(31)))
    plan = {"layout": {"mode": "full"}, "members": ["Ana", "Ken A.", "Bob G."],
            "items": [{"id": "C1", "type": "member-credits", "from": {"w": 2}, "to": {"w": 20}, "hideNames": ["ken a."]}]}
    compose(ws.dir, plan)
    item = next(i for i in json.loads((ws.out / "motion.json").read_text())["items"] if i["id"] == "C1")
    assert item["names"] == ["Ana", "Bob G."] and "hideNames" not in item


def test_final_reuses_the_camera_cut_until_something_changes(project, monkeypatch):
    import types
    from server import steps
    ws, _ = setup(project, list(range(31)))
    ws.update(lambda s: s.update(inputs={})) if (ws.dir / "edit.json").exists() else (ws.dir / "edit.json").write_text('{"inputs": {}}')
    runs = []

    def run(argv, label, **_):
        runs.append(label)
        if "camera" in label:
            (ws.out / "talking_cut.mp4").write_text(f"cut {len(runs)}")
    ctx = types.SimpleNamespace(ws=ws, run=run, progress=lambda *_: None)
    monkeypatch.setattr(steps, "vcut", lambda *_: [])
    monkeypatch.setattr(steps, "state", lambda _ctx: {"inputs": {}})
    steps._final_cut(ctx, True)
    assert runs == ["Full-resolution camera", "Preview copies"]  # cut once, not once per resolution
    steps._final_cut(ctx, True)
    assert len(runs) == 2
    steps._final_cut(ctx, False)  # another resolution
    assert len(runs) == 3
    edl = json.loads((ws.out / "edl.json").read_text())
    (ws.out / "edl.json").write_text(json.dumps({**edl, "segments": edl["segments"][:-1]}))
    steps._final_cut(ctx, False)  # another cut
    assert len(runs) == 5
