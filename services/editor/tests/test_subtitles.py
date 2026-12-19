def words(text):
    return [{"w": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(text.split())]


def said(result):
    return " ".join(w["w"] for w in result)


def test_names_are_spelled_like_the_cut_and_the_script():
    from vcut.subtitles import correct
    heard = words("The little connection works with Image Framework. It can sit on a nice stand.")
    cut = words("The OpenNextion works with ImageFrame fork. It can sit on a nice stand.")
    fixed = correct(heard, cut, "The OpenNextion works with ImmichFrame fork. It can sit on a nightstand.")
    assert said(fixed) == "The OpenNextion works with ImmichFrame fork. It can sit on a nightstand."
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(fixed, fixed[1:]))
    assert fixed[-1]["end"] == heard[-1]["end"]


def test_what_was_said_another_way_or_mistyped_in_the_script_stays_as_heard():
    from vcut.subtitles import correct
    heard = words("Your support helps. You can pause it without having to open the app.")
    script = "you r support helps.you can pause it with one tap."
    assert said(correct(heard, heard, script)) == said(heard)


def test_srt_of_the_rendered_video_uses_its_own_times(tmp_path):
    from server.timeline import Timeline
    srt = Timeline(tmp_path).srt(rendered=[{"w": "Hello", "start": 12.5, "end": 13.0}, {"w": "there.", "start": 13.1, "end": 13.6}])
    assert srt == "1\n00:00:12,500 --> 00:00:13,850\nHello there.\n"


def test_a_word_stretched_into_the_silence_after_it_gets_its_time_from_the_cut():
    from vcut.subtitles import fix_times
    cut = words("one two three four five six seven eight nine ten")
    cut = [{**w, "start": w["start"] + (6 if i > 4 else 0), "end": w["end"] + (6 if i > 4 else 0)} for i, w in enumerate(cut)]
    heard = [{**w, "start": w["start"] + 2, "end": w["end"] + 2} for w in cut]
    heard[4]["end"] = heard[5]["start"]
    fixed = fix_times(heard, cut)
    assert abs(fixed[4]["end"] - (cut[4]["end"] + 2)) < 1e-6
    assert fixed[5]["start"] == heard[5]["start"]
