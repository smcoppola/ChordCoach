"""
The difficulty grade (logic.utils.difficulty) and how imported songs keep it.

Grades are pinned as orderings and bands rather than exact numbers where the
point is the comparison: a harder variant of the same music must never grade
easier.
"""
import json

from logic.utils.difficulty import DIFFICULTY_ALGO, difficulty_raw, score_difficulty

C3, C4, D4, E4, F4, G4, A4, C5 = 48, 60, 62, 64, 65, 67, 69, 72
FIVE_FINGER = [C4, D4, E4, F4, G4, F4, E4, D4] * 4


def tempo(bpm):
    return [{"offset": 0.0, "bpm": float(bpm)}]


def piece(right=(), left=(), beat=1.0, start=0.0):
    """
    Steps from per-hand note lists. Each hand's entry is a pitch, a list of
    pitches (a chord) or None (a rest), one per `beat`.
    """
    by_offset = {}
    for hand, notes in (("right", right), ("left", left)):
        for i, n in enumerate(notes):
            if n is None:
                continue
            for p in (n if isinstance(n, (list, tuple)) else [n]):
                by_offset.setdefault(start + i * beat, []).append((p, hand))
    return [{"offset": off, "duration": beat,
             "pitches": [p for p, _ in notes], "hands": [h for _, h in notes],
             "durations": [beat] * len(notes), "ties": [None] * len(notes)}
            for off, notes in sorted(by_offset.items())]


def test_a_five_finger_tune_is_a_beginner_piece():
    assert score_difficulty(piece(FIVE_FINGER), tempo(80)) == 1
    with_bass = piece(FIVE_FINGER, [C3, None, None, None] * 8)
    assert score_difficulty(with_bass, tempo(80)) <= 2


def test_nothing_to_play_is_grade_one():
    assert score_difficulty([], tempo(100)) == 1
    rests = [{"offset": 0.0, "duration": 4.0, "pitches": [], "hands": [], "rests": [{}]}]
    assert score_difficulty(rests, tempo(100)) == 1


def test_tempo_counts():
    """The same notes are harder faster: speed is in notes per second, not per beat."""
    notes = piece(FIVE_FINGER, beat=0.5)
    assert score_difficulty(notes, tempo(160)) > score_difficulty(notes, tempo(60))


def test_leaps_count():
    steady = piece(FIVE_FINGER, beat=0.5)
    leaping = piece([p + (12 if i % 2 else 0) for i, p in enumerate(FIVE_FINGER)], beat=0.5)
    assert score_difficulty(leaping, tempo(140)) > score_difficulty(steady, tempo(140))


def test_left_hand_up_among_the_right_hand_counts():
    """The same left-hand line two octaves up, right under the melody, is harder."""
    melody = [C5, None, A4 + 3, None] * 8
    low = piece(melody, [None, C3, None, C3 + 7] * 8, beat=0.5)
    high = piece(melody, [None, C4 + 12 - 3, None, C4 + 7] * 8, beat=0.5)
    assert score_difficulty(high, tempo(120)) > score_difficulty(low, tempo(120))


def test_a_hard_half_is_not_averaged_away():
    """
    An easy first half must not hide a hard second half: the grade follows the
    hard sections. (A flourish of a few seconds in a long piece does not set
    the grade on its own — that is the percentile's job.)
    """
    leaping = [p + (12 if i % 2 else 0) for i, p in enumerate(FIVE_FINGER)]
    hard = piece(leaping * 8, beat=0.25)                       # 64 beats
    easy_then_hard = piece(FIVE_FINGER * 2) + piece(leaping * 8, beat=0.25, start=64.0)
    alone = difficulty_raw(hard, tempo(120))
    assert difficulty_raw(easy_then_hard, tempo(120)) >= alone - 1.0
    assert difficulty_raw(easy_then_hard, tempo(120)) > difficulty_raw(piece(FIVE_FINGER * 2), tempo(120)) + 3


def test_tie_continuations_are_not_struck_notes():
    """A note tied across steps is one note held, not a stream of repeated ones."""
    held = [{"offset": float(i), "duration": 1.0, "pitches": [C4], "hands": ["right"],
             "durations": [1.0], "ties": ["start" if i == 0 else "continue"]}
            for i in range(32)]
    assert score_difficulty(held, tempo(200)) == 1


def test_tempo_changes_are_honoured():
    notes = piece(FIVE_FINGER * 2, beat=0.5)
    slow = tempo(60)
    speeds_up = [{"offset": 0.0, "bpm": 60.0}, {"offset": 16.0, "bpm": 180.0}]
    assert difficulty_raw(notes, speeds_up) > difficulty_raw(notes, slow)


# ── Stored grades ───────────────────────────────────────────────────────────

def _write_record(user_dir, slug, steps, **extra):
    record = {
        "schema_version": 2, "id": f"user::{slug}", "title": slug, "artist": "Test",
        "level": "Grade 3", "key": "C Major", "key_sharps": 0, "bpm": 120.0,
        "tempo_map": tempo(120), "source_type": "musicxml", "hand_mode": "auto",
        "barlines": [], "steps": steps,
    }
    record.update(extra)
    with open(user_dir / f"{slug}.json", "w") as f:
        json.dump(record, f)


def test_grades_from_an_older_scorer_are_recomputed_on_load(tmp_user_songs_dir):
    from logic.services.music21_service import Music21Service

    leaping = piece([p + (12 if i % 2 else 0) for i, p in enumerate(FIVE_FINGER)], beat=0.5)
    _write_record(tmp_user_songs_dir, "old-grade", leaping)
    expected = f"Grade {score_difficulty(leaping, tempo(120))}"
    assert expected != "Grade 3"

    svc = Music21Service()
    entry = next(e for e in svc.library.entries() if e["id"] == "user::old-grade")
    assert entry["level"] == expected

    stored = json.loads((tmp_user_songs_dir / "old-grade.json").read_text())
    assert stored["level"] == expected
    assert stored["difficulty_algo"] == DIFFICULTY_ALGO


def test_a_current_grade_is_left_alone(tmp_user_songs_dir):
    """Once a record carries this scorer's version its stored grade is trusted."""
    from logic.services.music21_service import Music21Service

    _write_record(tmp_user_songs_dir, "current", piece(FIVE_FINGER),
                  level="Grade 6", difficulty_algo=DIFFICULTY_ALGO)
    svc = Music21Service()
    entry = next(e for e in svc.library.entries() if e["id"] == "user::current")
    assert entry["level"] == "Grade 6"
