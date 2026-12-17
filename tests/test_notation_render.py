"""
Exercises paint() end to end against a real QImage.

The original outage shipped green because no test ever called paint(): the
suite only covered pure helpers. These tests render actual pixels and assert
notes appear, so a dead draw path fails loudly instead of silently producing a
staff with nothing on it.
"""

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from ui.notation_view import (
    CAPSULE_HEIGHT_RATIO,
    ENHANCED_BARLINE_COLOR,
    ENHANCED_BG,
    ENHANCED_STAFF_FILL,
    NotationView,
    STAFF_SEPARATION_SPACES,
    STAFF_SPACE_RATIO,
)

PAPER = QColor("#fcfcfc")
WIDTH, HEIGHT = 1200, 500


@pytest.fixture
def view(notation_fonts):
    v = NotationView()
    v.setWidth(WIDTH)
    v.setHeight(HEIGHT)
    return v


def _render(view) -> QImage:
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32)
    image.fill(PAPER)
    painter = QPainter(image)
    try:
        view.paint(painter)
    finally:
        painter.end()
    return image


def _colored_pixel_count(image: QImage, region: QRectF) -> int:
    """
    Counts pixels that are neither paper nor greyscale.

    Staff lines, clefs and ledger lines are all grey, so a non-zero count means
    an actual finger-coloured capsule was drawn.
    """
    count = 0
    for y in range(int(region.top()), int(region.bottom()), 2):
        for x in range(int(region.left()), int(region.right()), 2):
            c = image.pixelColor(x, y)
            if c.red() == c.green() == c.blue():
                continue
            count += 1
    return count


def _ink_count(image: QImage, region: QRectF) -> int:
    """Counts any non-paper pixel in a region."""
    count = 0
    for y in range(int(region.top()), int(region.bottom()), 2):
        for x in range(int(region.left()), int(region.right()), 2):
            if image.pixelColor(x, y) != PAPER:
                count += 1
    return count


def _diff_pixel_count(image: QImage, blank_image: QImage, region: QRectF, step: int = 2) -> int:
    """Counts pixels in `region` that differ from a blank staff in the same style."""
    count = 0
    for y in range(int(region.top()), int(region.bottom()), step):
        for x in range(int(region.left()), int(region.right()), step):
            if image.pixel(x, y) != blank_image.pixel(x, y):
                count += 1
    return count


def _render_blank(notation_fonts, style: str, width: int = WIDTH, height: int = HEIGHT) -> QImage:
    """Renders an empty scrolling staff in `style` for diff-based pixel checks."""
    v = NotationView()
    v.setWidth(width)
    v.setHeight(height)
    v.notationStyle = style
    v.isScrollingMode = True
    v.scrollingNotes = []
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(PAPER)
    painter = QPainter(image)
    try:
        v.paint(painter)
    finally:
        painter.end()
    return image


def _scrolling_notes():
    return [
        {"pitch": 60, "hand": "R", "finger": 1, "start_beat": 0.0, "duration_beats": 1.0},
        {"pitch": 62, "hand": "R", "finger": 2, "start_beat": 1.0, "duration_beats": 1.0},
        {"pitch": 64, "hand": "R", "finger": 3, "start_beat": 2.0, "duration_beats": 2.0},
        {"pitch": 48, "hand": "L", "finger": 5, "start_beat": 0.0, "duration_beats": 4.0},
    ]


# --- The regression these tests exist for ----------------------------------

@pytest.mark.parametrize("style", ["enhanced", "traditional"])
def test_notes_are_drawn_in_both_styles(view, notation_fonts, style):
    blank = _render_blank(notation_fonts, style)

    view.notationStyle = style
    view.isScrollingMode = True
    view.scrollingNotes = _scrolling_notes()
    view.scrollBeat = 0.5

    image = _render(view)
    note_region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _diff_pixel_count(image, blank, note_region) > 100, (
        f"{style} style rendered no notes — the staff is empty"
    )


def test_enhanced_notes_are_finger_colored(view):
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollingNotes = _scrolling_notes()
    view.scrollBeat = 0.5

    image = _render(view)
    note_region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _colored_pixel_count(image, note_region) > 50, (
        "no coloured pixels found — pedagogical capsules did not render"
    )


def test_static_targets_render(view):
    view.notationStyle = "enhanced"
    view.isScrollingMode = False
    view.targetPitches = [
        {"pitch": 60, "hand": "R", "finger": 1},
        {"pitch": 64, "hand": "R", "finger": 3},
        {"pitch": 67, "hand": "R", "finger": 5},
    ]

    image = _render(view)
    note_region = QRectF(WIDTH * 0.2, 0, WIDTH * 0.4, HEIGHT)
    assert _colored_pixel_count(image, note_region) > 20


def test_monochrome_mode_renders(view, notation_fonts):
    blank = _render_blank(notation_fonts, "enhanced")

    view.notationStyle = "enhanced"
    view.notationColorMode = "monochrome"
    view.isScrollingMode = True
    view.scrollingNotes = _scrolling_notes()

    image = _render(view)
    note_region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _diff_pixel_count(image, blank, note_region) > 100


# --- Robustness -------------------------------------------------------------

def test_malformed_note_does_not_blank_the_staff(view):
    """
    A single bad note must cost only that note.

    Previously one failure inside the draw loop aborted paint() and lost every
    subsequent note in the frame.
    """
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollingNotes = [
        {"pitch": None, "hand": "R", "finger": 1, "start_beat": 0.0, "duration_beats": 1.0},
        {"pitch": 64, "hand": "R", "finger": 3, "start_beat": 1.0, "duration_beats": 1.0},
        {"pitch": 67, "hand": "R", "finger": 5, "start_beat": 2.0, "duration_beats": 1.0},
    ]

    image = _render(view)
    note_region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _colored_pixel_count(image, note_region) > 20, (
        "a malformed note wiped out the notes that follow it"
    )


@pytest.mark.parametrize("size", [(600, 300), (900, 450), (1920, 800)])
def test_renders_at_varied_pane_sizes(notation_fonts, size):
    width, height = size
    blank = _render_blank(notation_fonts, "enhanced", width=width, height=height)

    v = NotationView()
    v.setWidth(width)
    v.setHeight(height)
    v.notationStyle = "enhanced"
    v.isScrollingMode = True
    v.scrollingNotes = _scrolling_notes()

    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(PAPER)
    painter = QPainter(image)
    try:
        v.paint(painter)
    finally:
        painter.end()

    region = QRectF(width * 0.28, 0, width * 0.6, height)
    assert _diff_pixel_count(image, blank, region) > 30, f"nothing rendered at {width}x{height}"


def test_notes_stay_inside_the_content_clip(view):
    """
    Notes scrolling off the left must not paint over the clef and key signature.

    paint() installs a content clip at 15% of the width. The capsule's onset
    accent clips to the capsule shape, and doing that with Qt's default
    ReplaceClip discarded the outer clip and let the accent escape.
    """
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollingNotes = _scrolling_notes()
    # Scrolled far enough that the first notes are partway off the left edge.
    view.scrollBeat = 1.6

    image = _render(view)
    boundary = WIDTH * 0.15

    leftmost = None
    for y in range(0, HEIGHT, 2):
        for x in range(0, int(boundary)):
            c = image.pixelColor(x, y)
            if c.red() != c.green() or c.green() != c.blue():
                leftmost = x if leftmost is None else min(leftmost, x)
                break

    assert leftmost is None, (
        f"a coloured capsule painted at x={leftmost}, left of the content clip "
        f"at x={boundary:.0f}"
    )


def _stem(beat, is_treble, beam):
    return {"beat": beat, "is_treble": is_treble, "beam_state": beam}


def test_beam_groups_never_span_both_staves(view):
    """
    A beam group must stay on one staff.

    all_stems is ordered by beat across both hands, so grouping purely on beam
    state let a right-hand "start" pair with the next left-hand "continue" and
    draw a beam polygon from a treble stem tip down to a bass stem tip.
    """
    stems = [
        _stem(0.0, True, "start"),
        _stem(0.5, False, "continue"),   # left hand interleaved by beat
        _stem(1.0, True, "stop"),
    ]
    for group in view._group_beam_runs(stems):
        staves = {st["is_treble"] for st in group}
        assert len(staves) == 1, f"beam group mixes staves: {group}"


def test_beam_groups_still_form_on_a_single_staff(view):
    """The staff split must not break ordinary same-hand beaming."""
    stems = [
        _stem(0.0, True, "start"),
        _stem(0.5, True, "continue"),
        _stem(1.0, True, "stop"),
    ]
    groups = [g for g in view._group_beam_runs(stems) if len(g) > 1]
    assert len(groups) == 1
    assert len(groups[0]) == 3


def test_unbeamed_stems_do_not_group(view):
    stems = [_stem(0.0, True, None), _stem(0.5, True, None)]
    assert all(len(g) == 1 for g in view._group_beam_runs(stems))


def test_beams_do_not_span_the_two_staves_on_screen(view):
    """End-to-end companion: the interleaved case still renders."""
    view.notationStyle = "traditional"
    view.isScrollingMode = True
    view.scrollingNotes = [
        {"pitch": 71, "hand": "R", "finger": 1, "start_beat": 0.0,
         "duration_beats": 0.5, "beam": "start"},
        {"pitch": 50, "hand": "L", "finger": 1, "start_beat": 0.5,
         "duration_beats": 0.5, "beam": "continue"},
        {"pitch": 71, "hand": "R", "finger": 1, "start_beat": 1.0,
         "duration_beats": 0.5, "beam": "stop"},
    ]
    image = _render(view)
    assert _ink_count(image, QRectF(WIDTH * 0.25, 0, WIDTH * 0.5, HEIGHT)) > 20


def test_rests_render_without_error(view):
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollingNotes = [
        {"is_rest": True, "hand": "R", "start_beat": 0.0, "duration_beats": 1.0},
        {"pitch": 64, "hand": "R", "finger": 3, "start_beat": 1.0, "duration_beats": 1.0},
    ]
    image = _render(view)
    region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _colored_pixel_count(image, region) > 10


def test_eval_mode_does_not_borrow_the_scrolling_index(view):
    """
    Guards the index-provenance fix: the bisect index is built from
    scrollingNotes, so evaluation mode (which draws evalNotes) must not use it
    just because the two arrays happen to be the same length.
    """
    view.notationStyle = "enhanced"
    view.scrollingNotes = _scrolling_notes()
    view.displayMode = "evaluation"
    view.evalNotes = [
        {"pitch": 72, "hand": "R", "finger": 1, "start_beat": 0.0, "duration_beats": 1.0},
        {"pitch": 74, "hand": "R", "finger": 2, "start_beat": 1.0, "duration_beats": 1.0},
        {"pitch": 76, "hand": "R", "finger": 3, "start_beat": 2.0, "duration_beats": 1.0},
        {"pitch": 77, "hand": "R", "finger": 4, "start_beat": 3.0, "duration_beats": 1.0},
    ]
    assert len(view.evalNotes) == len(view.scrollingNotes)

    image = _render(view)
    region = QRectF(WIDTH * 0.28, 0, WIDTH * 0.6, HEIGHT)
    assert _colored_pixel_count(image, region) > 20


# --- Pixel-stable scrolling -------------------------------------------------

PPB = WIDTH * 0.10
START_X = WIDTH * 0.28


def _painter_on(dpr):
    """A painter on a surface with a device pixel ratio, as the app paints into."""
    image = QImage(int(WIDTH * dpr), int(HEIGHT * dpr), QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(dpr)
    image.fill(PAPER)
    return image, QPainter(image)


@pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
@pytest.mark.parametrize("beat", [0.0, 0.37, 1.06, 12.913])
def test_scroll_offset_lands_on_the_device_grid(view, dpr, beat):
    """
    The scroll translation is snapped to whole device pixels.

    Everything that scrolls moves by this one number, so snapping it holds each
    note at a fixed sub-pixel phase for the life of the piece.
    """
    _image, painter = _painter_on(dpr)
    try:
        offset = view._scroll_offset(painter, START_X, beat, PPB)
    finally:
        painter.end()

    device_px = offset * dpr
    assert device_px == pytest.approx(round(device_px), abs=1e-9), (
        f"offset {offset} is not a whole number of device pixels at dpr {dpr}"
    )
    raw = START_X - beat * PPB
    assert abs(offset - raw) <= 0.5 / dpr + 1e-9, (
        "snapping displaced the music by more than half a device pixel"
    )


def _render_scrolled(view, beat, dpr):
    image = QImage(int(WIDTH * dpr), int(HEIGHT * dpr), QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(dpr)
    image.fill(PAPER)
    painter = QPainter(image)
    try:
        view.scrollBeat = beat
        view.paint(painter)
    finally:
        painter.end()
    return image


def _offset_device_px(view, beat, dpr):
    _image, painter = _painter_on(dpr)
    try:
        return round(view._scroll_offset(painter, START_X, beat, PPB) * dpr)
    finally:
        painter.end()


def test_scrolled_frames_are_pixel_identical_once_shifted(view):
    """
    A note looks the same in every frame it appears in.

    With a fractional translation, every frame re-antialiased the capsule edges
    and re-placed the label at a new sub-pixel offset, so the ink shimmered as
    it travelled. Snapped, two frames differ by a whole-pixel shift and nothing
    else — which is what this asserts, on real pixels, at a fractional DPR,
    including a Bravura accidental label and a grand-staff barline.
    """
    dpr = 1.5
    note_beat = 6.0
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollingNotes = [
        {"is_barline": True, "hand": "R", "start_beat": note_beat, "duration_beats": 0.0},
        {"pitch": 66, "hand": "R", "finger": 4, "spelling": ("F", 1),
         "start_beat": note_beat, "duration_beats": 1.0},
    ]

    beat_a, beat_b = 2.0, 2.113
    image_a = _render_scrolled(view, beat_a, dpr)
    image_b = _render_scrolled(view, beat_b, dpr)

    offset_a = _offset_device_px(view, beat_a, dpr)
    shift = _offset_device_px(view, beat_b, dpr) - offset_a
    assert shift < 0, "the music should have moved left between the two frames"

    # The barline and capsule, plus margin. Kept clear of the clef so the
    # comparison only covers ink that actually scrolls.
    left = offset_a + int(note_beat * PPB * dpr) - int(10 * dpr)
    right = min(left + int((PPB + 40) * dpr), image_a.width())
    assert left + shift >= 0 and right > left

    mismatches = []
    for y in range(0, image_a.height()):
        for x in range(left, right):
            if image_a.pixel(x, y) != image_b.pixel(x + shift, y):
                mismatches.append((x, y))
                if len(mismatches) > 8:
                    break
        if len(mismatches) > 8:
            break

    assert not mismatches, (
        f"the same note rasterised differently between frames at {mismatches[:8]}; "
        "the scroll translation is not landing on whole device pixels"
    )


# --- Enhanced visual overhaul checks ----------------------------------------

def test_enhanced_paints_grey_backdrop_and_white_staff_bands_while_traditional_leaves_paper(notation_fonts):
    """Enhanced paints #E6E6E6 margins/gap and #FFFFFF staff bands; Traditional paints no background."""
    s = HEIGHT * STAFF_SPACE_RATIO
    half_sep = (s * STAFF_SEPARATION_SPACES) / 2.0
    treble_cy = (HEIGHT * 0.5) - half_sep
    bass_cy = (HEIGHT * 0.5) + half_sep

    sample_x = WIDTH // 2
    top_margin_y = int((treble_cy - 2.0 * s) * 0.5)
    treble_interior_y = int(treble_cy + 0.5 * s)
    gap_y = HEIGHT // 2
    bass_interior_y = int(bass_cy + 0.5 * s)
    bottom_margin_y = int((bass_cy + 2.0 * s + HEIGHT) * 0.5)

    enh = _render_blank(notation_fonts, "enhanced")
    bg = QColor(ENHANCED_BG)
    band = QColor(ENHANCED_STAFF_FILL)
    assert enh.pixelColor(sample_x, top_margin_y) == bg
    assert enh.pixelColor(sample_x, gap_y) == bg
    assert enh.pixelColor(sample_x, bottom_margin_y) == bg
    assert enh.pixelColor(sample_x, treble_interior_y) == band
    assert enh.pixelColor(sample_x, bass_interior_y) == band

    trad = _render_blank(notation_fonts, "traditional")
    for y in (top_margin_y, treble_interior_y, gap_y, bass_interior_y, bottom_margin_y):
        assert trad.pixelColor(sample_x, y) == PAPER


def test_enhanced_draws_grand_staff_barlines_and_opening_barline(view, notation_fonts):
    """Enhanced draws barlines across the inter-staff gap plus a beat-0 opening barline."""
    blank = _render_blank(notation_fonts, "enhanced")
    s = HEIGHT * STAFF_SPACE_RATIO
    half_sep = (s * STAFF_SEPARATION_SPACES) / 2.0
    treble_bottom = (HEIGHT * 0.5) - half_sep + 2.0 * s
    bass_top = (HEIGHT * 0.5) + half_sep - 2.0 * s
    # Sample the middle of the inter-staff gap, clear of E4's bottom-line capsule/halo.
    gap_top = treble_bottom + 20.0
    gap_h = (bass_top - 20.0) - gap_top

    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollBeat = 0.0
    view.scrollingNotes = [
        {"pitch": 64, "hand": "R", "finger": 3, "start_beat": 0.0, "duration_beats": 4.0},
        {"is_barline": True, "hand": "R", "start_beat": 4.0, "duration_beats": 0.0},
    ]
    image = _render(view)

    gap = view._capsule_gap(s)
    opening_x = START_X - gap / 2.0
    bar4_x = START_X + 4.0 * PPB - gap / 2.0

    for bx, label in ((opening_x, "opening beat-0 barline"), (bar4_x, "beat-4 barline")):
        strip = QRectF(bx - 4.0, gap_top, 8.0, gap_h)
        assert _diff_pixel_count(image, blank, strip, step=1) > 40, (
            f"missing {label} across inter-staff gap at x={bx:.1f}"
        )
        # Confirm the barline colour itself is painted at its centre.
        assert image.pixelColor(int(round(bx)), HEIGHT // 2) == QColor(ENHANCED_BARLINE_COLOR)

    # Without any barline items (e.g. SongNoteEditor strip), no opening barline is drawn.
    view.scrollingNotes = [
        {"pitch": 64, "hand": "R", "finger": 3, "start_beat": 0.0, "duration_beats": 4.0},
    ]
    no_bars = _render(view)
    opening_strip = QRectF(opening_x - 4.0, gap_top, 8.0, gap_h)
    assert _diff_pixel_count(no_bars, blank, opening_strip, step=1) == 0


def test_time_signatures_hidden_in_enhanced_and_drawn_in_traditional(view, notation_fonts):
    """Enhanced draws neither header nor inline time signatures; Traditional draws both."""
    s = HEIGHT * STAFF_SPACE_RATIO
    half_sep = (s * STAFF_SEPARATION_SPACES) / 2.0
    treble_cy = (HEIGHT * 0.5) - half_sep

    # 1. Header time signature region vs an empty slice of the same staff further right.
    sig_x = max(WIDTH * 0.16, START_X - s * 5.0)
    header_w = 40
    y_start = int(treble_cy - 2.0 * s + 3)
    y_end = int(treble_cy + 2.0 * s - 3)

    enh_blank = _render_blank(notation_fonts, "enhanced")
    trad_blank = _render_blank(notation_fonts, "traditional")

    enh_header_diffs = 0
    trad_header_diffs = 0
    ref_x0 = int(WIDTH * 0.6)
    hdr_x0 = int(sig_x - header_w / 2)
    for y in range(y_start, y_end):
        for dx in range(header_w):
            if enh_blank.pixel(hdr_x0 + dx, y) != enh_blank.pixel(ref_x0 + dx, y):
                enh_header_diffs += 1
            if trad_blank.pixel(hdr_x0 + dx, y) != trad_blank.pixel(ref_x0 + dx, y):
                trad_header_diffs += 1

    assert enh_header_diffs == 0, "Enhanced mode drew a header time signature"
    assert trad_header_diffs > 50, "Traditional mode failed to draw the header time signature"

    # 2. Inline time signature at beat 2.0.
    inline_ts = [{"is_time_sig": True, "hand": "R", "start_beat": 2.0, "numerator": 3, "denominator": 4}]
    ts_region = QRectF(START_X + 2.0 * PPB - 30, 0, 60, HEIGHT)

    view.isScrollingMode = True
    view.scrollBeat = 0.0
    view.scrollingNotes = inline_ts

    view.notationStyle = "enhanced"
    enh_inline = _render(view)
    assert _diff_pixel_count(enh_inline, enh_blank, ts_region, step=1) == 0, (
        "Enhanced mode drew an inline time signature"
    )

    view.notationStyle = "traditional"
    trad_inline = _render(view)
    assert _diff_pixel_count(trad_inline, trad_blank, ts_region, step=1) > 30, (
        "Traditional mode failed to draw an inline time signature"
    )


def test_accidental_label_renders_inside_capsule_and_not_above(view, notation_fonts):
    """An F♯ label draws white ink inside its capsule (including the ♯) and zero ink above it."""
    blank = _render_blank(notation_fonts, "enhanced")
    s = HEIGHT * STAFF_SPACE_RATIO
    half_sep = (s * STAFF_SEPARATION_SPACES) / 2.0
    treble_cy = (HEIGHT * 0.5) - half_sep

    note = {
        "pitch": 66,
        "hand": "R",
        "finger": 4,
        "start_beat": 2.0,
        "duration_beats": 1.0,
        "spelling": ("F", 1),
    }
    view.notationStyle = "enhanced"
    view.isScrollingMode = True
    view.scrollBeat = 0.0
    view.scrollingNotes = [note]
    image = _render(view)

    x = START_X + 2.0 * PPB
    cap_w = view._capsule_width(note, PPB, s, "F♯")
    h = s * CAPSULE_HEIGHT_RATIO
    # F4 is 3 diatonic steps below B4 (treble middle line).
    y = treble_cy + 1.5 * s
    top = y - h / 2.0
    bottom = y + h / 2.0

    # White ink inside the capsule for both the letter and the Bravura ♯.
    plan = view._plan_note_label("F♯", cap_w, h, s)
    start_x = view._label_start_x("F♯", plan["px"], x, cap_w, h, s)
    letter_adv = view._label_metrics(plan["px"]).horizontalAdvance("F")
    acc_left = int(start_x + letter_adv)
    acc_right = int(start_x + view._text_advance("F♯", plan["px"]) + 2)

    def _bright_pixels(x0, x1, y0, y1):
        n = 0
        for py in range(int(y0), int(y1)):
            for px in range(int(x0), int(x1)):
                c = image.pixelColor(px, py)
                if c.red() > 210 and c.green() > 210 and c.blue() > 210:
                    n += 1
        return n

    assert _bright_pixels(start_x, acc_left, top + 1, bottom - 1) > 15, "missing letter ink"
    assert _bright_pixels(acc_left, acc_right, top + 1, bottom - 1) > 4, "missing Bravura ♯ ink"

    # Zero ink protruding above the capsule's top edge.
    above_region = QRectF(x, top - 12.0, cap_w, 10.0)
    assert _diff_pixel_count(image, blank, above_region, step=1) == 0, (
        "accidental or label ink escaped above the capsule's top edge"
    )
