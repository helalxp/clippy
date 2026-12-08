"""Conservative measurement of a persistent full-width horizontal seam."""
from pathlib import Path
from statistics import median
from types import SimpleNamespace
import hashlib


def infer_panel_fit(images, top_percent, camera_on_top):
    """Estimate whether the content panel is filled or visibly letterboxed.

    This describes the reference presentation, not the original source crop;
    ambiguous or low-detail samples deliberately remain unknown.
    """
    from PIL import Image, ImageFilter, ImageStat

    if len(images) < 3 or not isinstance(top_percent, int) or not 10 <= top_percent <= 90:
        return 'unknown'
    votes = []
    for image in images[:12]:
        frame = image.convert('L').resize((180, 320), Image.Resampling.BOX)
        split = round(top_percent * 3.2)
        panel = frame.crop((0, split, 180, 320) if camera_on_top else (0, 0, 180, split))
        height = panel.height
        if height < 60:
            continue
        edges = panel.filter(ImageFilter.FIND_EDGES)
        def strength(top, bottom):
            return ImageStat.Stat(edges.crop((8, top, 172, bottom))).mean[0]
        top = strength(4, max(5, height // 10))
        mid = strength(height * 2 // 5, height * 3 // 5)
        bottom = strength(height - height // 10, height - 4)
        if mid < 4:
            continue
        if top < 2 and bottom < 2:
            votes.append('contain')
        elif min(top, bottom) >= 3 and min(top, bottom) >= mid * .10:
            votes.append('cover')
    for value in ('cover', 'contain'):
        if len(votes) >= 3 and votes.count(value) >= max(3, len(images[:12]) * .7):
            return value
    return 'unknown'


def horizontal_boundary(samples, evidence_root):
    from PIL import Image

    if len(samples) < 4:
        return None
    height, width = 192, 144
    frames = []
    root = Path(evidence_root).resolve(strict=True)
    for i, sample in enumerate(samples, 1):
        image_path = root / sample.relative_path
        if image_path.parent != root or image_path.is_symlink():
            return None
        with Image.open(image_path) as img:
            rgb = img.convert("RGB").resize((width, height), Image.Resampling.BOX)
        pixels = rgb.get_flattened_data() if hasattr(rgb, "get_flattened_data") else list(rgb.getdata())
        rows = []
        for y in range(round(height * .18), round(height * .82)):
            blocks = []
            for start in range(0, width, 18):
                blocks.append(median(
                    sum(abs(a-b) for a,b in zip(pixels[y*width+x],pixels[(y-1)*width+x])) / 3
                    for x in range(start,start+18)
                ))
            rows.append(median(blocks))
        frames.append((f"reference_frame_{i:03d}", rows))
    count = len(frames)
    minimum = max(4, (count * 2 + 2) // 3)
    candidates = []
    for start in range(count - minimum + 1):
        for stop in range(start + minimum, count + 1):
            window = frames[start:stop]
            pooled = [median(rows[i] for _, rows in window) for i in range(len(window[0][1]))]
            best = max(range(len(pooled)), key=pooled.__getitem__)
            competing = max((v for i, v in enumerate(pooled) if abs(i - best) > 4), default=0)
            if pooled[best] < 18 or pooled[best] < 1.35 * competing:
                continue
            support = [(asset, max(rows[max(0, best-1):best+2])) for asset, rows in window]
            supported = [(asset, value) for asset, value in support if value >= 18]
            if len(supported) < minimum or len(supported) / len(window) < .8:
                continue
            candidates.append((len(supported), pooled[best], best, supported))
    if not candidates:
        return None
    score, _, best, supported = max(candidates, key=lambda item: item[:2])
    if any(abs(other - best) > 4 and amount >= score - 1 for amount, _, other, _ in candidates):
        return None
    percent = round(100 * (best + round(height * .18)) / height)
    return {"top_percent": percent, "supporting_frames": len(supported), "sampled_frames": count,
            "supporting_asset_ids": [asset for asset, _ in supported],
            "evidence_asset_id": max(supported, key=lambda item: item[1])[0]}


def report_with_boundary(store, job_id, report):
    """Derive a missing seam from intact stored evidence, without rewriting a report."""
    if not isinstance(report, dict):
        return report
    deterministic = report.get("deterministic") or {}
    if not isinstance(deterministic, dict) or deterministic.get("horizontal_boundary") is not None:
        return report
    samples = deterministic.get("samples") or []
    if not isinstance(samples, list) or not 4 <= len(samples) <= 64:
        return report
    try:
        evidence = []
        for index, sample in enumerate(samples, 1):
            asset_id = f"reference_frame_{index:03d}"
            if not isinstance(sample, dict) or sample.get("asset_id") != asset_id:
                return report
            path = store.evidence_path(job_id, asset_id)
            if path.is_symlink() or path.stat().st_size > 16 * 1024 * 1024:
                return report
            if hashlib.sha256(path.read_bytes()).hexdigest() != sample.get("sha256"):
                return report
            evidence.append(SimpleNamespace(relative_path=path.name))
        boundary = horizontal_boundary(evidence, path.parent)
    except (OSError, ValueError, TypeError):
        return report
    if not boundary:
        return report
    return {**report, "deterministic": {**deterministic, "horizontal_boundary": boundary}}
