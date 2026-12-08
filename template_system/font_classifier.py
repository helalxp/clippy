"""Optional local font classifier using Storia AI's MIT-licensed ONNX model.

Model and labels: https://huggingface.co/storia/font-classify-onnx,
revision 86a4e773157cfc4db41844742851385bd5e5d1ca. Scores are
unverified suggestions, not proof of the typeface in the original video.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from pathlib import Path
import tempfile
import threading
import time
from urllib.parse import urljoin, urlsplit

import requests

MODEL_SIZE = 64057660
MODEL_SHA256 = '44aa3d46804aa55b7841a0eb6dcc9bb72badd6d01645e5c7448a70525655b7b6'
LABELS_SHA256 = 'eb33dd3ed758879cf555923ae1c5af08f067995eee4ebd54d269cfb4ed905f79'
MODEL_URL = 'https://huggingface.co/storia/font-classify-onnx/resolve/86a4e773157cfc4db41844742851385bd5e5d1ca/model.onnx'
_ALLOWED_HOSTS = {'huggingface.co', 'us.aws.cdn.hf.co', 'cdn-lfs.huggingface.co', 'cas-bridge.xethub.hf.co'}
_INSTALL_LOCK = threading.Lock()


def corroborated_family(matches, candidates):
    """Use local ranking only when a strong top match agrees with an AI candidate.

    Classifier scores are not calibrated probabilities; agreement still produces
    an estimate, never a confirmed identification.
    """
    if not matches or not isinstance(matches[0], dict):
        return None
    first = matches[0]
    score = first.get('score')
    second = matches[1].get('score', 0) if len(matches) > 1 and isinstance(matches[1], dict) else 0
    if not isinstance(score, (float, int)) or not isinstance(second, (float, int)) or score < .7 or score - second < .25:
        return None
    label = first.get('label')
    if not isinstance(label, str):
        return None
    family_key = re.sub(r'[^a-z0-9]', '', label.split('-', 1)[0].split('[', 1)[0].lower())
    for candidate in candidates or []:
        family = candidate.get('family') if isinstance(candidate, dict) else None
        if isinstance(family, str) and family_key and re.sub(r'[^a-z0-9]', '', family.lower()) == family_key:
            return family
    return None


def local_font_matches(report, store, job_id, model_dir):
    """Inspect at most eight text crops with an already installed local model."""
    if not model_status(model_dir)['ready']:
        return {}
    output = {}
    regions = (report or {}).get('text_regions') or []
    for region in [r for r in regions if isinstance(r, dict) and r.get('role') in ('caption', 'hook')][:8]:
        try:
            candidates = (region.get('typography') or {}).get('font_candidates') or []
            if not candidates or not region.get('evidence'):
                continue
            image = store.evidence_path(job_id, region['evidence'][0]['asset_id'])
            matches = find_fonts(image, region['box'], model_dir)
            family = corroborated_family(matches, candidates)
            if family:
                output[region['id']] = family
        except (OSError, ValueError, KeyError, RuntimeError):
            continue
    return output


def _class_names():
    content = Path(__file__).with_name('font_classifier_labels.yaml').read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(content).hexdigest() != LABELS_SHA256:
        raise ValueError('Font classifier labels failed integrity verification.')
    labels, active = [], False
    for line in content.decode('utf8').splitlines():
        if line == 'classnames:':
            active = True
        elif active and line.startswith('- '):
            labels.append(line[2:].strip("'\""))
        elif active:
            break
    if len(labels) != 3473:
        raise ValueError('Font classifier labels are invalid.')
    return labels


def model_status(model_dir):
    path = Path(model_dir) / 'font-classifier.onnx'
    if path.is_symlink() or not path.is_file() or path.stat().st_size != MODEL_SIZE:
        return {'ready': False}
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return {'ready': digest.hexdigest() == MODEL_SHA256}


def install_model(model_dir):
    """Download one pinned model; restrict redirects, size and hash before use."""
    if not _INSTALL_LOCK.acquire(blocking=False):
        raise RuntimeError('Font model installation is already in progress.')
    try:
        return _install_model(model_dir)
    finally:
        _INSTALL_LOCK.release()


def _install_model(model_dir):
    directory = Path(model_dir)
    directory.mkdir(parents=True, exist_ok=True)
    if model_status(directory)['ready']:
        return model_status(directory)
    url, response = MODEL_URL, None
    temp_path = None
    deadline = time.monotonic() + 180
    try:
        for _ in range(5):
            if time.monotonic() >= deadline:
                raise TimeoutError('Font model download timed out.')
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or parsed.hostname not in _ALLOWED_HOSTS or parsed.username or parsed.password or parsed.port not in (None, 443):
                raise ValueError('Font model download redirect is not trusted.')
            response = requests.get(url, stream=True, timeout=(5, 30), allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get('Location')
            response.close()
            if not location:
                raise ValueError('Font model download redirect is invalid.')
            url = urljoin(url, location)
        else:
            raise ValueError('Too many font model download redirects.')
        response.raise_for_status()
        digest, size = hashlib.sha256(), 0
        with tempfile.NamedTemporaryFile(dir=directory, prefix='.font-model-', suffix='.tmp', delete=False) as target:
            temp_path = Path(target.name)
            for chunk in response.iter_content(1024 * 1024):
                if time.monotonic() >= deadline:
                    raise TimeoutError('Font model download timed out.')
                size += len(chunk)
                if size > MODEL_SIZE:
                    raise ValueError('Font model download exceeds the expected size.')
                digest.update(chunk)
                target.write(chunk)
        if size != MODEL_SIZE or digest.hexdigest() != MODEL_SHA256:
            raise ValueError('Font model download failed integrity verification.')
        os.replace(temp_path, directory / 'font-classifier.onnx')
        temp_path = None
        return {'ready': True}
    finally:
        if response is not None:
            response.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def find_fonts(image_path, normalized_box, model_dir, limit=5):
    """Classify a reference-frame crop locally; return unverified model labels."""
    from PIL import Image
    import cv2
    import numpy as np

    try:
        x, y, width, height = (float(normalized_box[k]) for k in ('x', 'y', 'width', 'height'))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Invalid text region.') from exc
    if not all(math.isfinite(v) for v in (x, y, width, height)) or min(x, y) < 0 or max(x, y) >= 1 or min(width, height) <= 0 or x + width > 1.001 or y + height > 1.001:
        raise ValueError('Invalid text region.')
    width, height = min(width, 1 - x), min(height, 1 - y)
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError('Invalid result limit.')
    with Image.open(image_path) as image:
        if image.width * image.height > 40_000_000:
            raise ValueError('Reference frame is too large.')
        crop = image.convert('RGB').crop((int(x * image.width), int(y * image.height),
                                         math.ceil((x + width) * image.width), math.ceil((y + height) * image.height)))
    if crop.width < 4 or crop.height < 4:
        raise ValueError('Text region is too small to analyze.')
    if not model_status(model_dir)['ready']:
        raise FileNotFoundError('Font classifier model is not installed or failed verification.')
    image = np.asarray(crop)
    h, w = image.shape[:2]
    ratio = 320 / max(h, w)
    image = cv2.resize(image, (max(1, int(w * ratio)), max(1, int(h * ratio))))
    h, w = image.shape[:2]
    image = cv2.copyMakeBorder(image, (320-h)//2, 320-h-(320-h)//2,
                               (320-w)//2, 320-w-(320-w)//2, cv2.BORDER_CONSTANT, value=(255,255,255))
    image = (image.astype(np.float32) / 255 - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
    net = cv2.dnn.readNetFromONNX(str(Path(model_dir) / 'font-classifier.onnx'))
    net.setInput(image.transpose(2, 0, 1)[None])
    logits = net.forward().reshape(-1)
    labels = _class_names()
    if len(logits) != len(labels) or not np.isfinite(logits).all():
        raise ValueError('Font classifier returned an invalid result.')
    probabilities = np.exp(logits - np.max(logits))
    probabilities /= probabilities.sum()
    return [{'label': labels[i], 'score': float(probabilities[i])}
            for i in np.argsort(probabilities)[-limit:][::-1]]
