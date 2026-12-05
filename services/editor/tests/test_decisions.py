import importlib

import pytest

from .conftest import TEXT, make_words, write_prepared


def load(project):
    import server.config as config
    importlib.reload(config)
    from server.workspace import Workspace
    return config.settings, Workspace


def test_keeps_cut_everything_outside_the_list_and_list_pauses(project):
    settings, Workspace = load(project)
    from server import decisions as dec
    ws = Workspace(settings, "demo")
    words = make_words()
    write_prepared(ws.dir, words)
    # Drop the first "Today we build a cutter." take (words 3-7), keep the retake.
    result = dec.apply_keeps(ws, {"keeps": [{"from": 0, "to": 2, "note": "intro"}, {"from": 8, "to": len(TEXT) - 1}]})
    assert result == {"keeps": 2, "keptWords": len(TEXT) - 5, "words": len(TEXT)}
    d = ws.json("work/decisions.json")
    assert d["reviewed"] is True
    assert d["extra_cuts"] == [[3, 7, "not in keep-list"]]
    view = dec.view(ws)
    assert "✂ Today we build a video cutter." in view["text"]
    pauses = dec.pause_candidates(ws)
    assert any(p["after"] == 2 and p["join"] for p in pauses)
    dec.apply_pauses(ws, {"labels": [{"after": 2, "kind": "flow"}, {"after": 5, "kind": "topic"}]})
    assert ws.json("work/decisions.json")["gap_kinds"] == {"2": "flow"}  # word 5 was cut, so it is ignored


def test_keeps_reject_overlaps_and_bad_kinds(project):
    settings, Workspace = load(project)
    from server import decisions as dec
    from server.workspace import EditError
    ws = Workspace(settings, "demo")
    write_prepared(ws.dir, make_words())
    with pytest.raises(EditError, match="overlap"):
        dec.apply_keeps(ws, {"keeps": [[0, 5], [5, 8]]})
    with pytest.raises(EditError, match="outside"):
        dec.apply_keeps(ws, {"keeps": [[0, 500]]})
    dec.apply_keeps(ws, {"keeps": [[0, 10]]})
    with pytest.raises(EditError, match="Unknown pause kind"):
        dec.apply_pauses(ws, {"labels": [{"after": 2, "kind": "long"}]})


def test_speeds_and_moves_are_validated(project):
    settings, Workspace = load(project)
    from server import decisions as dec
    from server.workspace import EditError
    ws = Workspace(settings, "demo")
    write_prepared(ws.dir, make_words())
    dec.apply_keeps(ws, {"keeps": [[0, 2], [8, 12], [13, 20]], "speeds": [{"words": [13, 16], "rate": 1.5}],
                         "moves": [{"words": [13, 20], "before": 8}]})
    d = ws.json("work/decisions.json")
    assert d["speeds"] == [{"words": [13, 16], "rate": 1.5}]
    assert d["moves"] == [{"words": [13, 20], "before": 8}]
    with pytest.raises(EditError, match="own keep range"):
        dec.apply_keeps(ws, {"keeps": [[0, 20]], "moves": [{"words": [13, 16], "before": 8}]})
