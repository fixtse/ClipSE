"""Stage 5->6: turn word-level decisions into a frame-exact edit list (`edl.json`) shared by BOTH videos.

Every join sits inside real silence measured from the loudness envelope, sized by semantic pause kind:
  `mid` -> speaker's natural word gap · `comma` -> 0.15 s · `flow` (same topic) -> 0.35 s · `topic` -> 0.85 s.
Supports segment reordering (`moves`), speed-ups (`speeds`, e.g. 1.5x prompt dictation), and multi-part edges.
"""
from __future__ import annotations

import math
from fractions import Fraction

import re

import numpy as np

from .analyze import load_decisions, punct_class
from .audio import ENV_HOP, Envelope
from .common import Project, fmt_time, load_editor_config, load_json, save_json
from .transcribe import load_words

MIN_RUN = 0.06       # minimum silence duration to count as a pause (skips stop-consonant closures)
TAIL_MIN = 0.06      # minimum decay kept after a word's last audible sound
PRE_MIN = 0.04       # minimum pre-roll kept before a word's onset
HARD_TAIL = 0.03     # frame rounding may never eat into these
HARD_PRE = 0.02
CONTINUES = {"that", "which", "who", "whom", "whose", "will", "would", "to", "of", "for", "with", "than", "because",
             "where", "when", "while", "if", "is", "are", "was", "were", "means", "mean"}
PAUSE_EDGE_DB = 16.0
FLOW_TOPIC = {"flow": 0.35, "topic": 0.85}


def _spoken_number(w: str) -> bool:
    """"250", "2,000", "3.5", "20%", "$40": a number said in words, not a model name like "ONX3248G035"."""
    return re.fullmatch(r"[$€£]?\d[\d,.]*(%|st|nd|rd|th|s|k|m)?[.,;:!?]?", w.strip()) is not None


class Pauses:
    def __init__(self, words: list[dict], env: Envelope):
        self.words = words
        self.env = env
        self.edge_db = PAUSE_EDGE_DB
        self._cache: dict[int, tuple[float, float] | None] = {}

    def after(self, k: int) -> tuple[float, float] | None:
        """Removable silence between word k and k+1: `(end of k's sound, onset of k+1)`."""
        if k in self._cache:
            return self._cache[k]
        w, n = self.words[k], self.words[k + 1]
        dur_w = max(0.0, w["end"] - w["start"])
        dur_n = max(0.0, n["end"] - n["start"])
        r0 = max(w["start"] + 0.6 * dur_w, w["end"] - 0.25)
        r1 = min(n["start"] + 0.4 * dur_n, n["start"] + 0.15)
        res = None
        if r1 - r0 > MIN_RUN:
            env = self.env
            a, b = env.i(r0), env.i(r1)
            seg = env.db[max(0, a - 2): b + 3]
            sm = np.array([np.median(seg[k:k + 5]) for k in range(len(seg) - 4)])[: b - a] if len(seg) > 5 else env.db[a:b]
            mask = sm < max(env.thr, env.floor + self.edge_db)
            need = max(1, int(round(MIN_RUN / 0.005)))
            runs, start = [], None
            for i, s in enumerate(np.append(mask, False)):
                if s and start is None:
                    start = i
                elif not s and start is not None:
                    if i - start >= need:
                        runs.append((start, i))
                    start = None
            gap = n["start"] - w["end"]
            near_a = [r for r in runs if env.t(a + r[0]) <= w["end"] + 0.35]
            near_b = [r for r in runs if env.t(a + r[1]) >= n["start"] - 0.35]
            off = env.t(a + near_a[0][0]) if near_a else (w["end"] + 0.05 if gap > 0.4 else None)
            on = env.t(a + near_b[-1][1]) if near_b else (n["start"] - 0.04 if gap > 0.4 else None)
            if off is not None and on is not None and on - off >= MIN_RUN:
                res = (off, on)
        self._cache[k] = res
        return res


def _cut_set(decisions: dict, n_words: int) -> tuple[set[int], dict[int, dict]]:
    cut: set[int] = set()
    why: dict[int, dict] = {}
    for c in decisions["cuts"]:
        if c.get("accept"):
            for k in range(c["words"][0], c["words"][1] + 1):
                cut.add(k)
                why.setdefault(k, c)
    for item in decisions.get("extra_cuts", []):
        a, b = item[0], item[1]
        reason = item[2] if len(item) > 2 else "manual"
        for k in range(a, b + 1):
            cut.add(k)
            why.setdefault(k, {"id": "manual", "type": "manual", "reason": reason})
    for a, b in decisions.get("force_keep", []):
        for k in range(a, b + 1):
            cut.discard(k)
            why.pop(k, None)
    return {k for k in cut if 0 <= k < n_words}, why


def _apply_moves(segments: list[list[int]], moves: list[dict], words: list[dict], fps) -> list[list[int]]:
    """Reorder a kept word range (`{"words": [first, last], "before": w}`) onto the shared CFR grid."""
    for mv in moves:
        a, b = mv["words"]
        bw = mv["before"]
        fa = int(round(words[a]["start"] * fps))
        fb = int(round(words[b]["end"] * fps))
        fw = int(round(words[bw]["start"] * fps))
        ia = next(i for i, (s, e) in enumerate(segments) if s <= fa < e)
        ib = next(i for i, (s, e) in enumerate(segments) if s < fb <= e)
        it = next(i for i, (s, e) in enumerate(segments) if s <= fw < e)
        if ia > 0 and segments[ia - 1][1] == segments[ia][0]:
            raise SystemExit(f"move {a}-{b}: word {a} does not start after a join (make it its own keep range)")
        if ib + 1 < len(segments) and segments[ib][1] == segments[ib + 1][0]:
            raise SystemExit(f"move {a}-{b}: word {b} does not end before a join (make it its own keep range)")
        if it > 0 and segments[it - 1][1] == segments[it][0]:
            raise SystemExit(f"move {a}-{b}: target word {bw} does not start after a join")
        if ia <= it <= ib + 1:
            continue
        block = segments[ia:ib + 1]
        rest = segments[:ia] + segments[ib + 1:]
        it = next(i for i, sg in enumerate(rest) if sg is segments[it])
        segments = rest[:it] + block + rest[it:]
        print(f"[edl] moved words {a}-{b} ({len(block)} segments) before word {bw}" + (f": {mv['note']}" if mv.get("note") else ""))
    return segments


def seg_len(sg: dict) -> int:
    return sg.get("n_out", sg["src_end"] - sg["src_start"])


def _apply_speeds(segments: list[list[int]], speeds: list[dict], words: list[dict], fps) -> list[list]:
    """Play specified word ranges at `rate` (e.g. 1.5x): frames drop evenly, audio time-stretches keeping pitch."""
    rngs = []
    for sp in speeds:
        a, b = sp["words"]
        f0 = int(round((words[a]["start"] - 0.04) * fps))
        f1 = int(round((words[b]["end"] + 0.04) * fps))
        rngs.append((f0, f1, float(sp.get("rate", 1.5))))
    out = []
    for s, e in segments:
        cuts = sorted({s, e, *[x for f0, f1, _ in rngs for x in (f0, f1) if s < x < e]})
        for a, b in zip(cuts, cuts[1:]):
            rate = next((r for f0, f1, r in rngs if f0 <= a and b <= f1), 1.0)
            out.append([a, b, rate])
    return out


SOFT_TAIL_MAX = 0.35    # how far past the detected pause start a word's soft ending may run
SOFT_ONSET_MAX = 0.15   # how far before the detected pause end the next word's soft start may begin
SOFT_BRIDGE = 0.05      # quiet dips shorter than this inside the soft edge do not end it


def _sound_end(env: Envelope, t0: float, limit: float) -> float:
    """Where audible sound that continues from `t0` actually stops (before `limit`): the transcript and the speech
    threshold both miss quiet word endings, which a shortened pause then cuts off."""
    soft = env.thr  # the recording's own speech threshold: above room noise, below soft consonants
    a, b = env.i(t0), env.i(min(limit, t0 + SOFT_TAIL_MAX))
    last, quiet = a, 0
    for k in range(a, b):
        if env.db[k] > soft:
            last, quiet = k, 0
        else:
            quiet += 1
            if quiet * ENV_HOP > SOFT_BRIDGE:
                break
    return env.t(last) if last > a else t0


def _sound_start(env: Envelope, t1: float, limit: float) -> float:
    """Where audible sound leading into `t1` actually starts (after `limit`): soft onsets ("s", "h", "f")."""
    soft = env.thr  # the recording's own speech threshold: above room noise, below soft consonants
    a, b = env.i(max(limit, t1 - SOFT_ONSET_MAX)), env.i(t1)
    first, quiet = b, 0
    for k in range(b - 1, a - 1, -1):
        if env.db[k] > soft:
            first, quiet = k, 0
        else:
            quiet += 1
            if quiet * ENV_HOP > SOFT_BRIDGE:
                break
    return env.t(first) if first < b else t1


MAX_HOLD = 6.0       # longest extra hold after a line (s)


def _quiet_start(words: list[dict], env: Envelope, near: float, dur: float) -> float | None:
    """Start of a stretch of real room silence `dur` long in the recording (between two words, nobody speaking),
    as close to `near` as possible: what a hold plays when the pause after the line is too short."""
    best = None
    for w, n in zip(words, words[1:]):
        t0, t1 = w["end"] + 0.25, n["start"] - 0.2
        if t1 - t0 < dur:
            continue
        start = min(max(t0, near), t1 - dur) if t0 <= near <= t1 else t0
        a, b = env.i(start), env.i(start + dur)
        if b <= a or float(np.max(env.db[a:b])) >= env.thr:
            continue
        dist = abs(start - near)
        if best is None or dist < best[0]:
            best = (dist, start)
    return best[1] if best else None


def _apply_holds(segments: list, holds: dict[int, float], words: list[dict], joins: list[dict], pauses: "Pauses",
                 env: Envelope, fps: Fraction) -> list:
    """Hold the picture and room sound for a few extra seconds after a line (`holds`: word -> seconds), so a graphic
    has time to be seen. The silence the cut trimmed right after the line comes back first (seamless); what is still
    missing is real silence from nearby in the recording (the speaker quiet on camera)."""
    def to_f(t: float) -> int:
        return int(round(t * fps))

    def ft(f: int) -> float:
        return float(f / fps)

    segs = [list(x) for x in segments]
    for a, secs in sorted(holds.items()):
        need = to_f(secs)
        end_t = words[a]["end"]
        k = next((i for i, (s, e, r) in enumerate(segs) if r == 1 and ft(s) <= end_t <= ft(e) + 0.05), None)
        if k is None or need <= 0:
            continue
        s, e, _ = segs[k]
        if ft(e) > end_t + 0.3 and a + 1 < len(words):
            # The segment runs on into the next word (pause kept as recorded): split it inside the pause.
            p = pauses.after(a)
            x = max(s + 1, min(e - 1, to_f((p[0] if p else end_t) + TAIL_MIN)))
            segs[k:k + 1] = [[s, x, 1], [x, e, 1]]
            e = x
        j = next((j for j in joins if j.get("after_word") == a and not j.get("cut_words") and j["src_frames"][0] == e), None)
        if j:
            take = min(need, j["src_frames"][1] - e)
            if take > 0:
                segs[k][1] = e + take
                e += take
                need -= take
        if need > 0:
            start = _quiet_start(words, env, end_t, ft(need))
            if start is not None:
                f0 = to_f(start)
                segs.insert(k + 1, [f0, f0 + need, 1])
    return [tuple(x) for x in segs]


def build_edl(project: Project) -> dict:
    probe = load_json(project.work / "probe.json")
    words = load_words(project)
    decisions = load_decisions(project)
    cfg_pauses = load_editor_config().get("pause_settings") or {}
    st = {**cfg_pauses, **decisions["settings"]}
    env = Envelope(np.load(project.work / "envelope.npy"))
    pauses = Pauses(words, env)
    pauses.edge_db = st.get("pause_edge_db", PAUSE_EDGE_DB)
    fps = Fraction(probe["fps"])
    total_frames = int(math.floor(probe["duration"] * fps))
    nat = st.get("mid_gap_to") or st.get("natural_gap") or 0.1
    nat = max(nat, TAIL_MIN + PRE_MIN)

    cut, why = _cut_set(decisions, len(words))
    kept = [k for k in range(len(words)) if k not in cut]
    if not kept:
        raise SystemExit("Every word is cut. Check decisions.json.")
    gap_kinds = {int(k): v for k, v in decisions.get("gap_kinds", {}).items()}

    def to_frame(t: float) -> int:
        return int(round(t * fps))

    def ft(f: int) -> float:
        return float(f / fps)

    removals: list[tuple[int, int, dict]] = []

    k0 = kept[0]
    lo = 0.0
    if k0 > 0:
        p = pauses.after(k0 - 1)
        lo = (p[0] + HARD_TAIL) if p else words[k0 - 1]["end"]
    p_on = pauses.after(k0 - 1)[1] if k0 > 0 and pauses.after(k0 - 1) else words[k0]["start"]
    head = max(lo, min(p_on, words[k0]["start"]) - st["head_s"], 0.0)
    if st.get("head_at") is not None:
        head = st["head_at"]
    if to_frame(head) > 0:
        removals.append((0, to_frame(head), {"kind": "head", "cut_words": [0, k0 - 1] if k0 > 0 else None,
                                             "before_word": k0}))

    kl = kept[-1]
    hi = probe["duration"]
    if kl < len(words) - 1:
        p = pauses.after(kl)
        hi = (p[1] - HARD_PRE) if p else words[kl + 1]["start"]
    p_off = pauses.after(kl)[0] if kl < len(words) - 1 and pauses.after(kl) else words[kl]["end"]
    tail = min(hi, max(p_off, words[kl]["end"]) + st["tail_s"], probe["duration"])
    if st.get("tail_at") is not None:
        tail = st["tail_at"]
    if to_frame(tail) < total_frames:
        removals.append((to_frame(tail), total_frames, {"kind": "tail", "after_word": kl,
                                                         "cut_words": [kl + 1, len(words) - 1] if kl < len(words) - 1 else None}))

    for a, b in zip(kept, kept[1:]):
        adjacent = b == a + 1
        kind = gap_kinds.get(a) or punct_class(words[a]["w"])
        if kind == "sentence" and words[b]["w"].lower().strip('.,?!"“”—') in CONTINUES:
            kind = "comma"
        if kind == "keep" and adjacent:
            continue
        # Spoken numbers ("two hundred and fifty five" -> "255") are one token the aligner can't time: it squeezes the
        # word and its tail ("five") lands in what looks like a short pause after it. Leave short gaps next to a plain
        # number alone; model names with digits ("ONX3248G035") and real long silences are trimmed as usual.
        if adjacent and (_spoken_number(words[a]["w"]) or _spoken_number(words[b]["w"])) and \
                words[b]["start"] - words[a]["end"] < 1.2:
            continue
        pa = pauses.after(a)
        pb = pauses.after(b - 1)
        tight_a, tight_b = pa is None, pb is None
        if pa:
            off_a, avail_a = pa[0], pa[1] - pa[0]
        else:
            nxt = words[a + 1]["start"]
            off_a, avail_a = env.quietest(min(words[a]["end"], nxt) - 0.05, max(words[a]["end"], nxt) + 0.04), 0.0
        if words[a].get("hard_end") and not adjacent:
            pa, tight_a = None, True
            off_a, avail_a = words[a]["end"], 0.0
        if words[b].get("hard_start"):
            pb, tight_b = None, True
            on_b, avail_b = words[b]["start"], 0.0
        elif pb:
            on_b, avail_b = pb[1], pb[1] - pb[0]
        else:
            prv = words[b - 1]["end"]
            on_b, avail_b = env.quietest(min(words[b]["start"], prv) - 0.04, max(words[b]["start"], prv) + 0.05), 0.0
        # Shortened pause: where the word's sound really stops and the next one's starts (the transcript and the speech
        # threshold miss quiet endings like the "v" of "five"). The kept pause still counts from the usual edges, so the
        # rhythm is unchanged; the cut only moves when it would clip that sound. On by default (`sound_edges: 0` = off).
        end_a = start_b = None
        if st.get("sound_edges", True) and pa and adjacent:
            end_a = _sound_end(env, off_a, on_b - 0.05)
            start_b = _sound_start(env, on_b, end_a + 0.05)

        if adjacent:
            if not pa:
                continue
            g = on_b - off_a
            if kind in ("flow", "topic"):
                target = st.get(f"{kind}_gap_to", FLOW_TOPIC[kind])
                if not st["tighten_pauses"] or g <= target:
                    continue
                jtype = "pause"
            elif kind == "sentence":
                if not st["tighten_pauses"] or g <= st["sentence_gap_over"]:
                    continue
                target, jtype = st["sentence_gap_to"], "pause"
            elif kind == "comma":
                if not st["tighten_pauses"] or g <= st["comma_gap_over"]:
                    continue
                target, jtype = st["comma_gap_to"], "pause"
            else:
                if g <= st["mid_gap_over"]:
                    continue
                target, jtype = nat, "mid_sentence"
            avail_a = avail_b = g
            source = None
        else:
            target = {"sentence": st["sentence_gap_to"], "comma": st["comma_gap_to"],
                      "flow": st.get("flow_gap_to", FLOW_TOPIC["flow"]),
                      "topic": st.get("topic_gap_to", FLOW_TOPIC["topic"])}.get(kind, nat)
            src = why.get(a + 1) or {}
            jtype = src.get("type", "cut")
            source = src

        x = min(max(TAIL_MIN, target * 0.55), avail_a) if avail_a else 0.0
        y = min(max(PRE_MIN, target - x), avail_b) if avail_b else 0.0
        if x + y < target and avail_a > x:
            x = min(avail_a, target - y)
        a_end, a_start = off_a + x, on_b - y
        if end_a is not None and start_b is not None:
            a_end = max(a_end, end_a + TAIL_MIN)
            a_start = min(a_start, start_b - PRE_MIN)
            if a_start <= a_end:
                continue  # nothing silent left to remove between the two sounds
        ef, sf = to_frame(a_end), to_frame(a_start)
        if not tight_a:
            while ft(ef) < off_a + HARD_TAIL:
                ef += 1
        if not tight_b:
            while ft(sf) > on_b - HARD_PRE:
                sf -= 1
        if sf <= ef:
            continue
        removals.append((ef, sf, {
            "kind": jtype, "after_word": a, "before_word": b, "tight": tight_a or tight_b,
            "tight_a": tight_a, "tight_b": tight_b, "a_end": round(a_end, 4), "a_start": round(a_start, 4),
            "cut_words": None if adjacent else [a + 1, b - 1],
            "mid_sentence": kind == "mid",
            "cut_id": source.get("id") if source else None,
            "reason": source.get("reason") if source else f"{kind} pause {on_b - off_a:.2f}s -> {target:.2f}s",
            "kept_gap": round(x + y, 3),
        }))

    removals.sort(key=lambda r: r[0])
    segments, cursor = [], 0
    joins = []
    for s, e, meta in removals:
        s, e = max(s, cursor), min(e, total_frames)
        if e <= s:
            continue
        if s > cursor:
            segments.append([cursor, s])
        cursor = e
        meta["src_frames"] = [s, e]
        joins.append(meta)
    if cursor < total_frames:
        segments.append([cursor, total_frames])
    segments = _apply_moves(segments, decisions.get("moves", []), words, fps)
    segments = _apply_speeds(segments, decisions.get("speeds", []), words, fps)
    kept_set = set(kept)
    holds = {}
    for k_, v_ in (decisions.get("holds") or {}).items():
        try:
            if int(k_) in kept_set and 0 < float(v_) <= MAX_HOLD:
                holds[int(k_)] = float(v_)
        except (TypeError, ValueError):
            continue
    if holds:
        segments = _apply_holds(segments, holds, words, joins, pauses, env, fps)

    out_frames, seg_objs = 0, []
    ends_at = {j["src_frames"][0]: j for j in joins}
    starts_at = {j["src_frames"][1]: j for j in joins}
    half = 0.5 / float(fps)
    for s, e, rate in segments:
        js, je = starts_at.get(s), ends_at.get(e)
        d_s = (js["a_start"] - ft(s)) if js and js.get("tight_b") else None
        d_e = (je["a_end"] - ft(e)) if je and je.get("tight_a") else None
        cands = [d for d in (d_s, d_e) if d is not None]
        if len(cands) == 2:
            delta = min(cands, key=lambda d: env.db[env.i(ft(s) + d)] + env.db[env.i(ft(e) + d)])
        else:
            delta = cands[0] if cands else 0.0
        delta = max(-half, min(half, delta)) if rate == 1 else 0.0
        n_out = e - s if rate == 1 else max(1, int(round((e - s) / rate)))
        so = {
            "src_start": s, "src_end": e, "out_start": out_frames,
            "src_start_s": round(ft(s), 4), "src_end_s": round(ft(e), 4), "out_start_s": round(ft(out_frames), 4),
            "audio_offset_s": round(delta, 4),
        }
        if rate != 1:
            so["rate"], so["n_out"] = rate, n_out
        seg_objs.append(so)
        out_frames += n_out

    def seg_for(t: float) -> dict | None:
        for sg in seg_objs:
            if sg["src_start_s"] + sg["audio_offset_s"] <= t < sg["src_end_s"] + sg["audio_offset_s"]:
                return sg
        return None

    def src_to_out(t: float, sg: dict) -> float:
        return (t - (sg["src_start_s"] + sg["audio_offset_s"])) / sg.get("rate", 1) + sg["out_start_s"]

    for j in joins:
        s, _ = j["src_frames"]
        prev = next((sg for sg in seg_objs if sg["src_end"] == s), None)
        j["out_frame"] = prev["out_start"] + seg_len(prev) if prev else 0
        j["out_s"] = round(ft(j["out_frame"]), 3)
        j["removed_s"] = round(ft(j["src_frames"][1] - j["src_frames"][0]), 3)
        if j.get("after_word") is not None:
            a = j["after_word"]
            j["text_before"] = " ".join(w["w"] for w in words[max(0, a - 6):a + 1])
        if j.get("before_word") is not None:
            b = j["before_word"]
            j["text_after"] = " ".join(w["w"] for w in words[b:b + 6])
        if j.get("cut_words"):
            ca, cb = j["cut_words"]
            j["cut_text"] = " ".join(w["w"] for w in words[ca:cb + 1])
        if prev is not None and decisions.get("moves"):
            k = seg_objs.index(prev)
            nxt = seg_objs[k + 1] if k + 1 < len(seg_objs) else None
            if nxt is not None and nxt["src_start"] != j["src_frames"][1]:
                j["moved"] = True
                bw = next((kk for kk in kept if words[kk]["start"] >= nxt["src_start_s"] - 0.02), None)
                if bw is not None:
                    j["before_word"] = bw
                    j["text_after"] = " ".join(w["w"] for w in words[bw:bw + 6])

    joins.sort(key=lambda j: j["out_frame"])

    tw = []
    for k in kept:
        w = words[k]
        sg = seg_for(w["start"]) or seg_for((w["start"] + w["end"]) / 2)
        if sg is None:
            continue
        seg_end = float((sg["out_start"] + seg_len(sg)) / fps)
        s0 = max(sg["out_start_s"], src_to_out(w["start"], sg))
        e0 = min(seg_end, src_to_out(w["end"], sg))
        tw.append({"w": w["w"], "start": round(s0, 3), "end": round(max(s0, e0), 3), "src_i": k})
    tw.sort(key=lambda x: x["start"])

    edl = {
        "version": 1,
        "fps": str(fps),
        "fps_float": float(fps),
        "source_frames": total_frames,
        "out_frames": out_frames,
        "source_s": round(ft(total_frames), 3),
        "out_s": round(ft(out_frames), 3),
        "natural_gap": nat,
        "segments": seg_objs,
        "joins": joins,
    }
    save_json(project.out / "edl.json", edl)
    save_json(project.out / "transcript_cut.json", {"fps": str(fps), "words": tw})
    write_review(project, edl, words, decisions, cut)
    return edl


def write_review(project: Project, edl: dict, words: list[dict], decisions: dict, cut: set[int]) -> None:
    joins = edl["joins"]
    content = [j for j in joins if j.get("cut_words")]
    mids = [j for j in joins if j["kind"] == "mid_sentence" or j.get("mid_sentence")]
    pauses = [j for j in joins if j["kind"] == "pause"]
    tight = [j for j in joins if j.get("tight")]
    lines = [
        f"# Cut review: {project.name}",
        "",
        f"**{fmt_time(edl['source_s'])} -> {fmt_time(edl['out_s'])}** "
        f"({edl['source_s'] - edl['out_s']:.1f}s removed) · {edl['fps']} fps · "
        f"{len(edl['segments'])} segments · {len(cut)} words cut",
        "",
        f"- {len(content)} cuts removing words (retakes, restarts, fillers)",
        f"- {len(mids)} mid-sentence joins (closed to {int(edl['natural_gap'] * 1000)} ms, natural word gap)",
        f"- {len(pauses)} pauses shaped",
        "",
    ]
    if tight:
        lines += ["## ⚠️ Tight joins (no silence at the cut point — listen to these)", ""]
        for j in tight:
            lines.append(f"- `{fmt_time(j['out_s'])}` …{j.get('text_before', '')} ‖ {j.get('text_after', '')}…")
        lines.append("")
    lines += ["## Removed words", "", "Time = position in the **cut** video where the join happens.", ""]
    for j in content:
        where = {"head": "start of video", "tail": "end of video"}.get(j["kind"], "")
        label = j["kind"] + (" · mid-sentence join" if j.get("mid_sentence") else "") + (f" · {where}" if where else "")
        lines.append(f"- `{fmt_time(j['out_s'])}` ✂️ {label} ({j['removed_s']:.1f}s): ~~{j.get('cut_text', '')[:200]}~~")
        lines.append(f"  - joins: …{j.get('text_before', '')} ‖ {j.get('text_after', '')}…")
    if mids:
        lines += ["", "## Mid-sentence joins (spot-check)", ""]
        for j in mids:
            lines.append(f"- `{fmt_time(j['out_s'])}` …{j.get('text_before', '')} ‖ {j.get('text_after', '')}… "
                         f"(removed {j['removed_s']:.2f}s, kept gap {int(j['kept_gap'] * 1000)} ms)")
    lines += ["", "## Final script (what the cut says)", ""]
    kept_text = " ".join(w["w"] for k, w in enumerate(words) if k not in cut)
    lines.append(kept_text)
    (project.out / "review.md").write_text("\n".join(lines) + "\n")
