"""
How hard a piece is to play, as a grade from 1 to 10.

A piece is as hard as its hard passages, so the grade is not an average over
the whole piece. The piece is cut into overlapping sections a few seconds long
(the tempo map turns beats into seconds), each section is scored, and the
grade leans on the hardest of them. An easy first page does not hide a
difficult second one.

A section's score is built from what a teacher would point at, per hand:

  speed       how fast the hands have to move, in notes per second
  position    how much keyboard one hand covers within a second, notes it is
              still holding included — past a five-finger position means a
              stretch or a shift
  leaps       jumps out of the hand's position, weighted by how little time
              there is to make them
  close hands the left hand playing right under or among the right hand's
              notes, so the hands share the same few keys
  register    notes far off their own staff: a left hand up in the treble is
              read on a pile of ledger lines below the bass clef's
  chromatic   notes outside the piece's best-fitting key signature
  chords      several notes at once in one hand
  together    both hands striking at once

Each term runs from 0 to 1 and a section's score is 1 plus their weighted sum.
Rest-only steps and tie continuations are notation, not work for the hands,
and are ignored.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from typing import Dict, List, Optional, Sequence, Tuple

# Bump when the grade a piece gets changes, so stored grades are recomputed.
DIFFICULTY_ALGO = 2

# Semitones one hand covers without a stretch: thumb to little finger in a
# five-finger position is about a sixth.
COMFORTABLE_SPAN = 9
# The window, in seconds, over which a hand's notes count as one position.
POSITION_WINDOW_S = 1.0
# The left hand's top note this close below the right hand's lowest (or above
# it) puts the hands on the same few keys.
CLOSE_HANDS = 4
# Notes two or more ledger lines off their hand's staff, which is always
# treble for the right hand and bass for the left.
HOME_RANGE = {"right": (58, 83), "left": (37, 63)}

SECTION_S = 8.0
SECTION_HOP_S = 4.0
# The grade is this blend of the sections' scores: mostly the hard passages,
# a little of the piece as a whole.
HARD_PERCENTILE = 0.85
HARD_SHARE = 0.75

WEIGHTS = {
    "speed": 2.5,
    "position": 1.5,
    "leaps": 1.5,
    "close_hands": 1.0,
    "register": 1.0,
    "chromatic": 1.0,
    "chords": 1.0,
    "together": 0.75,
}

_MAJOR = (0, 2, 4, 5, 7, 9, 11)


def score_difficulty(steps: Sequence[dict], tempo_map: Optional[Sequence[dict]] = None) -> int:
    """The grade, 1–10."""
    raw = difficulty_raw(steps, tempo_map)
    return max(1, min(10, int(math.floor(raw + 0.5))))


def difficulty_raw(steps: Sequence[dict], tempo_map: Optional[Sequence[dict]] = None) -> float:
    """The unrounded grade."""
    sections = section_scores(steps, tempo_map)
    if not sections:
        return 1.0
    totals = [1.0 + sum(WEIGHTS[k] * f[k] for k in WEIGHTS) for f in sections]
    mean = sum(totals) / len(totals)
    return HARD_SHARE * _percentile(totals, HARD_PERCENTILE) + (1.0 - HARD_SHARE) * mean


def difficulty_features(steps: Sequence[dict],
                        tempo_map: Optional[Sequence[dict]] = None) -> Dict[str, float]:
    """Each term at the piece's hard end (its 85th percentile over sections), 0–1."""
    sections = section_scores(steps, tempo_map)
    if not sections:
        return {}
    return {k: _percentile([f[k] for f in sections], HARD_PERCENTILE) for k in WEIGHTS}


def section_scores(steps: Sequence[dict],
                   tempo_map: Optional[Sequence[dict]] = None) -> List[Dict[str, float]]:
    """The terms for each section of the piece, in order."""
    to_sec = _beat_clock(tempo_map)
    hands = _hand_events(steps, to_sec)
    if not any(hands.values()):
        return []

    in_key = _key_pitch_classes(steps)
    marks = {h: _event_marks(h, evs, hands, in_key) for h, evs in hands.items()}

    end = max(e.start for evs in hands.values() for e in evs)
    sections = []
    t = 0.0
    while True:
        sec = _section_terms(hands, marks, t, t + SECTION_S)
        if sec is not None:
            sections.append(sec)
        if t + SECTION_S > end:
            break
        t += SECTION_HOP_S
    return sections


# ── Timing ──────────────────────────────────────────────────────────────────

def _beat_clock(tempo_map: Optional[Sequence[dict]]):
    """A function from beats (quarter notes) to seconds, honouring tempo changes."""
    changes = sorted(((float(t.get("offset", 0.0)), float(t.get("bpm") or 0.0))
                      for t in (tempo_map or [])), key=lambda c: c[0])
    changes = [(o, b) for o, b in changes if b > 0]
    if not changes or changes[0][0] > 0.0:
        changes.insert(0, (0.0, changes[0][1] if changes else 100.0))

    starts = [o for o, _ in changes]
    secs = [0.0]
    for (o0, b0), (o1, _b1) in zip(changes, changes[1:]):
        secs.append(secs[-1] + (o1 - o0) * 60.0 / b0)

    def to_sec(beat: float) -> float:
        i = max(0, bisect_right(starts, beat) - 1)
        return secs[i] + (beat - starts[i]) * 60.0 / changes[i][1]

    return to_sec


class _Event:
    """What one hand strikes at one moment."""
    __slots__ = ("start", "end", "pitches")

    def __init__(self, start: float, end: float, pitches: List[int]):
        self.start, self.end, self.pitches = start, end, pitches

    @property
    def low(self) -> int:
        return self.pitches[0]

    @property
    def high(self) -> int:
        return self.pitches[-1]


def _hand_events(steps: Sequence[dict], to_sec) -> Dict[str, List[_Event]]:
    out: Dict[str, List[_Event]] = {"right": [], "left": []}
    for s in steps:
        pitches = s.get("pitches") or []
        if not pitches:
            continue
        hands = s.get("hands") or []
        durs = s.get("durations") or []
        ties = s.get("ties") or []
        off = float(s.get("offset", 0.0))
        start = to_sec(off)
        per: Dict[str, Tuple[List[int], float]] = {}
        for i, p in enumerate(pitches):
            if (ties[i] if i < len(ties) else None) in ("stop", "continue"):
                continue
            h = hands[i] if i < len(hands) and hands[i] in out else "right"
            d = float(durs[i]) if i < len(durs) else float(s.get("duration", 1.0))
            ps, end = per.get(h, ([], start))
            ps.append(int(p))
            per[h] = (ps, max(end, to_sec(off + d)))
        for h, (ps, end) in per.items():
            out[h].append(_Event(start, end, sorted(ps)))
    for evs in out.values():
        evs.sort(key=lambda e: e.start)
    return out


def _key_pitch_classes(steps: Sequence[dict]) -> set:
    """The best-fitting major (or relative minor) scale's pitch classes."""
    counts = [0] * 12
    for s in steps:
        for p in s.get("pitches") or []:
            counts[int(p) % 12] += 1
    tonic = max(range(12), key=lambda t: sum(counts[(t + d) % 12] for d in _MAJOR))
    return {(tonic + d) % 12 for d in _MAJOR}


# ── Per-event marks ─────────────────────────────────────────────────────────

def _event_marks(hand: str, evs: List[_Event], hands: Dict[str, List[_Event]],
                 in_key: set) -> List[Dict[str, float]]:
    other = hands["right" if hand == "left" else "left"]
    other_starts = [e.start for e in other]
    home_lo, home_hi = HOME_RANGE[hand]
    marks = []
    j = 0
    for i, ev in enumerate(evs):
        t = ev.start

        # Position: this note, what the hand still holds, and what comes
        # within the next POSITION_WINDOW_S.
        lo, hi = ev.low, ev.high
        for k in range(max(0, i - 8), i):
            if evs[k].end > t + 0.02:
                lo, hi = min(lo, evs[k].low), max(hi, evs[k].high)
        j = max(j, i + 1)
        while j < len(evs) and evs[j].start < t + POSITION_WINDOW_S:
            j += 1
        for k in range(i + 1, j):
            lo, hi = min(lo, evs[k].low), max(hi, evs[k].high)
        position = _clamp01((hi - lo - COMFORTABLE_SPAN) / 12.0)

        # Leap into this event out of the last one's position. A step or two
        # beyond it is just playing; an octave's jump in a quarter second
        # scores 1.
        leap = 0.0
        if i > 0:
            prev = evs[i - 1]
            dt = t - prev.start
            beyond = max(prev.low - ev.low, ev.high - prev.high, 0) - 4
            if beyond > 0 and dt > 0.02:
                leap = _clamp01(beyond / 8.0 * min(1.0, 0.25 / dt))

        # Close hands: the other hand's notes struck around now, or held through it.
        close = 0.0
        if other:
            a = bisect_left(other_starts, t - 0.6)
            b = bisect_right(other_starts, t + 0.6)
            near = [e for e in other[max(0, a - 4):b] if e.end > t - 0.6]
            if near:
                if hand == "left":
                    gap = min(e.low for e in near) - ev.high
                else:
                    gap = ev.low - max(e.high for e in near)
                close = 1.0 if gap <= CLOSE_HANDS else 0.0

        n = len(ev.pitches)
        register = sum(1 for p in ev.pitches if p < home_lo or p > home_hi) / n
        chromatic = sum(1 for p in ev.pitches if p % 12 not in in_key) / n

        marks.append({"position": position, "leap": leap, "close": close,
                      "register": register, "chromatic": chromatic, "notes": float(n)})
    return marks


# ── Sections ────────────────────────────────────────────────────────────────

def _section_terms(hands, marks, t0: float, t1: float) -> Optional[Dict[str, float]]:
    picked = {}
    for h, evs in hands.items():
        lo = bisect_left([e.start for e in evs], t0)
        hi = bisect_left([e.start for e in evs], t1)
        picked[h] = (evs[lo:hi], marks[h][lo:hi])
    all_marks = [m for _evs, ms in picked.values() for m in ms]
    if len(all_marks) < 3:
        return None

    def mean(key, ms=all_marks):
        return sum(m[key] for m in ms) / len(ms) if ms else 0.0

    # Speed: the busier hand's pace, or the two hands' combined pace when they
    # alternate (a little less: each hand gets a moment between its notes).
    rates = []
    for evs, _ms in picked.values():
        gaps = [b.start - a.start for a, b in zip(evs, evs[1:]) if b.start - a.start > 0.02]
        if len(gaps) >= 2:
            rates.append(1.0 / max(0.05, _percentile(gaps, 0.5)))
    onsets = sorted({round(e.start, 3) for evs, _ in picked.values() for e in evs})
    both = [b - a for a, b in zip(onsets, onsets[1:]) if b - a > 0.02]
    if len(both) >= 2:
        rates.append(0.8 / max(0.05, _percentile(both, 0.5)))
    rate = max(rates) if rates else 0.0
    # 1 note/s scores 0, 10 notes/s scores 1, on a log scale.
    speed = _clamp01(math.log10(rate)) if rate > 1.0 else 0.0

    leaps = _clamp01(3.0 * mean("leap"))

    left_ms = picked["left"][1]
    right_ms = picked["right"][1]
    close_hands = _clamp01(2.0 * max(mean("close", left_ms), mean("close", right_ms)))

    register = _clamp01(2.0 * mean("register"))
    chromatic = _clamp01(4.0 * mean("chromatic"))
    chords = _clamp01((mean("notes") - 1.0) / 2.0)

    left_on = {round(e.start, 3) for e in picked["left"][0]}
    right_on = {round(e.start, 3) for e in picked["right"][0]}
    together = len(left_on & right_on) / len(left_on | right_on) if (left_on | right_on) else 0.0

    return {
        "speed": speed,
        "position": _clamp01(2.0 * mean("position")),
        "leaps": leaps,
        "close_hands": close_hands,
        "register": register,
        "chromatic": chromatic,
        "chords": chords,
        "together": together,
    }


def _percentile(xs: List[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))
