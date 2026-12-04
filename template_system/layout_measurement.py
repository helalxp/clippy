"""Conservative measurement of a persistent full-width horizontal seam."""
from pathlib import Path
from statistics import median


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
    pooled = [median(s[i] for _,s in frames) for i in range(len(frames[0][1]))]
    best = max(range(len(pooled)), key=pooled.__getitem__)
    competing = max((strength for i,strength in enumerate(pooled) if abs(i-best)>4), default=0)
    support = [(asset, max(scores[max(0,best-1):best+2])) for asset,scores in frames]
    supported = [(asset,value) for asset,value in support if value>=18]
    if pooled[best] < 18 or pooled[best] < 1.5 * competing or len(supported)/len(frames) < .8:
        return None
    percent = round(100 * (best + round(height * .18)) / height)
    return {"top_percent":percent, "supporting_frames":len(supported), "sampled_frames":len(frames),
            "evidence_asset_id":max(supported,key=lambda item:item[1])[0]}
