"""Select a small, purpose-specific set of already verified frame evidence."""
from io import BytesIO
from math import isfinite

PASS_LIMITS = {"composition and palette": 4, "text and graphics": 8, "motion and timing": 8}
PASS_GUIDANCE = {
    "composition and palette": (
        "A split needs an observable division between independently framed regions. "
        "Distinguish full-frame multi-person shots from single-subject framing, and a small overlay from a true split. "
        "If you cannot locate a boundary, omit subject_regions instead of guessing a ratio. "
        "If split, say what is in each panel without putting percentages in the description. "
        "Describe visible color treatment, not what grade or filter was applied."
    ),
    "text and graphics": (
        "Group the same caption style across frames into one finding, with up to three representative citations. "
        "At most three caption styles in total; do not transcribe the words or report one caption per frame. "
        "Only describe animation with a close frame sequence showing the change. Distinguish captions from titles, logos, "
        "watermarks and gameplay UI. Describe base fill separately from changing emphasis colors. "
         "Put stable base fill in fill_color and distinct changing emphasis colors in accent_colors. "
        "Do not assume all bright words share the same color. Describe font shape first, "
        "and list a font by name only as a defensible visual lookalike. Look at the actual letter contours; "
        "record upright versus italic and tight versus wide letter spacing independently of the font name. "
        "Keep visually distinct style variants distinct. An on-screen action description or watermark is not a speech caption."
    ),
    "motion and timing": (
        "Local cut candidates are not verified edits. Different shots across a sampling gap "
        "do not establish the transition type. Only name a transition from a close before/during/after sequence "
        "showing how it happens; otherwise omit it or use uncertain. A bright frame alone is not a flash edit."
    ),
}


def _text_detail(frame):
    """Cheap proxy for high-contrast small strokes. It does not claim to detect text."""
    from PIL import Image, ImageFilter

    with Image.open(BytesIO(frame.image_bytes)) as full:
        full.thumbnail((128, 176))
        gray = full.convert("L")
        edges = gray.filter(ImageFilter.FIND_EDGES)
        pixels = edges.get_flattened_data() if hasattr(edges, "get_flattened_data") else list(edges.getdata())
        width, height = gray.size
    if width < 12 or height < 12:
        return 0.0
    x0, x1 = width // 8, width - width // 8
    counts = [
        sum(value >= 65 for value in pixels[y * width + x0:y * width + x1])
        for y in range(height // 7, height - height // 8)
    ]
    peak = max((sum(counts[i:i+4]) for i in range(len(counts) - 3)), default=0)
    return (peak - 4 * sum(counts) / len(counts)) / (4 * (x1 - x0))


def select_frames(frames, label, limit, cut_candidates=()):
    """Bound cost while representing multiple moments and prioritizing relevant evidence."""
    from .interpretation import _selected_indices

    frames = sorted(frames, key=lambda frame: frame.timestamp_ms)
    if len(frames) <= limit:
        return frames
    if label == "text and graphics":
        scores = {}
        for index, frame in enumerate(frames):
            try:
                scores[index] = _text_detail(frame)
            except (OSError, ValueError):
                scores[index] = 0.0
        selected = []
        for group in range(limit):
            start = group * len(frames) // limit
            stop = (group + 1) * len(frames) // limit
            center = (start + stop - 1) / 2
            selected.append(max(range(start, stop), key=lambda index: (scores[index], -abs(index-center))))
        return [frames[index] for index in selected]

    if label == "motion and timing":
        selected = set(_selected_indices(len(frames), max(1, limit // 2)))
        for cut in cut_candidates:
            if not isfinite(cut):
                continue
            after = next((i for i, frame in enumerate(frames) if frame.timestamp_ms > cut * 1000), 0)
            if not after or frames[after].timestamp_ms - frames[after-1].timestamp_ms > 1000:
                continue
            pair = {after - 1, after}
            if len(selected | pair) <= limit:
                selected.update(pair)
        for index in _selected_indices(len(frames), limit):
            if len(selected) == limit:
                break
            selected.add(index)
        return [frames[index] for index in sorted(selected)]
    return [frames[index] for index in _selected_indices(len(frames), limit)]
