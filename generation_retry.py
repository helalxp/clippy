"""Local-only handoff to retry clip selection with the prepared job source."""
import json
from pathlib import Path

EXIT_CODE = 75
_FILENAME = ".gemini-clip-retry.json"


def save(output_dir, source, title, transcript, layout, subtitle_band):
    path = Path(source).resolve(strict=True)
    stat = path.stat()
    target = Path(output_dir) / _FILENAME
    payload = dict(source=str(path), title=title, size=stat.st_size,
                   mtime_ns=stat.st_mtime_ns, transcript=bool(transcript),
                   layout=layout, subtitle_band=subtitle_band)
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(payload), encoding="utf-8")
    temp.replace(target)


def load(output_dir, uploaded_source):
    """Read only the original upload or a file in the current job directory."""
    try:
        root = Path(output_dir).resolve(strict=True)
        marker = root / _FILENAME
        if marker.is_symlink():
            return None
        cached = json.loads(marker.read_text(encoding="utf-8"))
        if (not isinstance(cached, dict)
                or not isinstance(cached.get("title"), str) or not cached["title"]
                or type(cached.get("transcript")) is not bool
                or cached.get("layout") not in (None, "none", "screencast", "split")
                or (cached.get("subtitle_band") is not None
                    and not 0 < cached["subtitle_band"] < 1)):
            return None
        source = Path(cached["source"])
        resolved = source.resolve(strict=True)
        if uploaded_source:
            if resolved != Path(uploaded_source).resolve(strict=True):
                return None
        elif resolved.parent != root:
            return None
        if source != resolved or not resolved.is_file():
            return None
        stat = resolved.stat()
        if (stat.st_size, stat.st_mtime_ns) != (cached["size"], cached["mtime_ns"]):
            return None
        transcript = root / ".transcript_checkpoint.json"
        if cached["transcript"] and (transcript.is_symlink() or not transcript.is_file()):
            return None
        return cached
    except (OSError, TypeError, ValueError, KeyError, RuntimeError):
        return None


def clear(output_dir):
    try:
        (Path(output_dir) / _FILENAME).unlink(missing_ok=True)
    except OSError:
        pass
