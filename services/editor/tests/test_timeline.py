import json

from .conftest import make_words, write_cut


def test_srt_and_chapters_include_chapter_card_time(tmp_path):
    from server.timeline import Timeline, youtube_chapter_problems
    words = make_words()
    pdir = tmp_path / "p"
    write_cut(pdir, words, list(range(len(words))))
    cut = json.loads((pdir / "out/transcript_cut.json").read_text())["words"]
    first_of_sync = next(w for w in cut if w["w"] == "First")
    (pdir / "out/motion.json").write_text(json.dumps({
        "chapterSeconds": 2.0,
        "chapters": [{"number": 1, "title": "Sync", "at": {"w": first_of_sync["src_i"], "pad": -0.05}}],
        "items": [],
    }))
    tl = Timeline(pdir)
    assert tl.final_s == tl.cut_s + 2.0
    chapters = tl.chapters()
    assert chapters[0] == {"startSeconds": 0.0, "title": "Intro"}
    card_at = round((first_of_sync["start"] - 0.05) * 30) / 30
    assert abs(chapters[1]["startSeconds"] - card_at) < 1e-3
    srt = tl.srt()
    assert srt.startswith("1\n00:00:00,000 --> ")
    # The cue that starts with "First" is shifted by the 2 s card.
    block = next(b for b in srt.split("\n\n") if "First" in b.splitlines()[2])
    start = block.splitlines()[1].split(" --> ")[0]
    h, m, rest = start.split(":")
    s, ms = rest.split(",")
    assert abs(int(m) * 60 + int(s) + int(ms) / 1000 - (first_of_sync["start"] + 2.0)) < 0.01
    assert "YouTube needs at least 3 chapters" in " ".join(youtube_chapter_problems(chapters, tl.final_s))
    sentences = tl.sentences()
    assert sentences[0]["text"].startswith("Hi I'm Sam.")
    assert any(s["finalStart"] > s["cutStart"] for s in sentences)
