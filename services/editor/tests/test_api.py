import json

import pytest


def test_token_is_required(client):
    assert client.get("/catalog", headers={"Authorization": "Bearer nope"}).status_code == 401
    body = client.get("/catalog").json()
    assert {g["type"] for g in body["graphics"]} >= {"callout", "scene-steps", "scene-image"}


def test_create_edit_links_inputs_and_validates_media(client, project):
    media = project["media"]
    bad = client.put("/edits/demo", json={"inputs": {"talking": "/etc/passwd"}})
    assert bad.status_code == 400 and "outside" in bad.json()["detail"]
    r = client.put("/edits/demo", json={"title": "Demo", "language": "es",
                                        "inputs": {"talking": str(media / "talking.mp4")},
                                        "settings": {"layout": "classic", "accent": "#00FF88", "font": "outfit"}})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["inputs"]["screen"] == st["inputs"]["talking"]  # camera-only shoot
    assert st["hasScreen"] is False and st["layoutMode"] == "full"
    inputs = project["projects"] / "demo/inputs"
    assert (inputs / "talking.mp4").is_symlink() and (inputs / "screen.mp4").resolve() == media / "talking.mp4"
    assert st["revs"]["inputs"] == 1
    # Same inputs again do not invalidate anything
    r = client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}})
    assert r.json()["revs"]["inputs"] == 1
    r = client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4"), "screen": str(media / "screen.mp4")}})
    assert r.json()["revs"]["inputs"] == 2 and r.json()["hasScreen"] is True and r.json()["layoutMode"] == "classic"


def test_unknown_steps_ids_and_file_escapes_are_refused(client, project):
    media = project["media"]
    client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}})
    assert client.post("/edits/demo/jobs", json={"step": "rm"}).status_code == 400
    assert client.get("/edits/../etc").status_code in (400, 404)
    assert client.put("/edits/bad.id", json={}).status_code == 400
    assert client.get("/edits/demo/files/../../secret").status_code == 404
    assert client.get("/edits/demo/files/inputs/talking.mp4").status_code == 404
    (project["projects"] / "demo/out/x.txt").write_text("hi")
    assert client.get("/edits/demo/files/out/x.txt").text == "hi"


def test_build_before_keeps_fails_and_is_recorded(client, project):
    import time
    media = project["media"]
    client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}})
    (project["projects"] / "demo/work/decisions.json").write_text(json.dumps({"reviewed": False}))
    job = client.post("/edits/demo/jobs", json={"step": "build"}).json()
    assert job["status"] in ("queued", "running", "failed")
    for _ in range(50):
        st = client.get("/edits/demo").json()
        if st["job"]["status"] == "failed":
            break
        time.sleep(0.05)
    assert st["job"]["status"] == "failed" and "keep list" in st["job"]["error"]
    assert st["stages"]["build"]["status"] == "failed"


def test_resolve_job_reports_failure_to_the_shared_handoff(client, project):
    import time

    media = project["media"]
    client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}})
    folder = "Resolve/Timeline-00000000-0000-0000-0000-000000000001"
    outside = client.post("/edits/demo/jobs", json={"step": "resolve", "options": {
        "dest": str(project["tmp"] / folder),
    }})
    assert outside.status_code == 400

    destination = media / folder
    queued = client.post("/edits/demo/jobs", json={"step": "resolve", "options": {"dest": str(destination)}})
    assert queued.status_code == 202
    error_file = destination / "error.txt"
    for _ in range(50):
        if error_file.exists():
            break
        time.sleep(0.05)
    assert "Build the current cut" in error_file.read_text()
    assert not (destination / "Timeline.fcpxml").exists()


def test_delete_keeps_the_original_recordings(client, project):
    media = project["media"]
    client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}})
    assert client.delete("/edits/demo").status_code == 200
    assert (media / "talking.mp4").read_bytes() == b"fake"
    assert not (project["projects"] / "demo").exists()


def test_broll_picks_are_saved_and_limited_to_media(client, project):
    media = project["media"]
    assert client.put("/edits/demo", json={"inputs": {"talking": str(media / "talking.mp4")}}).status_code == 200
    assert client.get("/edits/demo/broll-picks").json() == {}
    saved = client.put("/edits/demo/broll-picks", json={"picks": {"s1:close-up": [str(media / "screen.mp4")]}})
    assert saved.status_code == 200 and saved.json() == {"s1:close-up": [str(media / "screen.mp4")]}
    assert client.get("/edits/demo/broll-picks").json()["s1:close-up"] == [str(media / "screen.mp4")]
    assert client.put("/edits/demo/broll-picks", json={"picks": {"x": ["/etc/passwd"]}}).status_code == 400
