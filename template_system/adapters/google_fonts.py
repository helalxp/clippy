"""Resolve an exact family from Google Fonts into a portable font asset."""
import re
import threading
import time
from urllib.parse import urlsplit

import requests

from ..assets import MAX_FONT_BYTES, inspect_font_payload

_lookup_lock = threading.Lock()
_metadata_lock = threading.Lock()


def _read(url, limit, *, strict_missing=False, **kwargs):
    response = requests.get(url, timeout=(3, 8), stream=True, allow_redirects=False, **kwargs)
    try:
        if response.status_code != 200:
            if strict_missing and response.status_code != 404:
                raise ValueError('Font metadata is unavailable.')
            return None
        parts, size = [], 0
        for chunk in response.iter_content(chunk_size=65536):
            size += len(chunk)
            if size > limit:
                if strict_missing:
                    raise ValueError('Font metadata exceeds the size limit.')
                return None
            parts.append(chunk)
        return b''.join(parts)
    finally:
        response.close()


def download_font(family):
    """Return a validated exact-family font, or None if unavailable.

    The CSS service is a catalog lookup, not visual identification. A legacy
    user agent requests an SFNT font usable by the existing renderers.
    """
    if not isinstance(family, str) or not re.fullmatch(r"[\w .'-]{1,120}", family, re.UNICODE):
        return None
    try:
        css = _read('https://fonts.googleapis.com/css2', 128 * 1024,
                    params={'family': family}, headers={'User-Agent': 'Mozilla/4.0'})
        matched_family = family
        if not css:
            suffix = re.fullmatch(r'(.+?)\s+(?:(ExtraBold|SemiBold|ExtraLight|Black|Bold|Medium|Regular|Light|Thin)(?:\s+(Italic))?|(Italic))', family, re.I)
            if suffix:
                matched_family = suffix.group(1)
                weight = {'thin': 100, 'extralight': 200, 'light': 300, 'regular': 400, 'medium': 500,
                          'semibold': 600, 'bold': 700, 'extrabold': 800, 'black': 900}[(suffix.group(2) or 'regular').lower()]
                italic = bool(suffix.group(3) or suffix.group(4))
                request_family = f'{matched_family}:ital,wght@1,{weight}' if italic else f'{matched_family}:wght@{weight}'
                css = _read('https://fonts.googleapis.com/css2', 128 * 1024,
                            params={'family': request_family},
                            headers={'User-Agent': 'Mozilla/4.0'})
        if not css:
            return None
        css = css.decode('utf-8')
        matches = re.findall(r"font-family\s*:\s*['\"]([^'\"]+)['\"]", css, re.I)
        if not matches or any(item.casefold() != matched_family.casefold() for item in matches):
            return None
        urls = re.findall(r"url\(\s*['\"]?(https://[^)'\"\s]+)", css, re.I)
        for url in urls:
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or parsed.netloc != 'fonts.gstatic.com' or not parsed.path.lower().endswith(('.ttf', '.otf')):
                continue
            payload = _read(url, MAX_FONT_BYTES)
            if payload:
                media_type, extension = inspect_font_payload(payload)
                return payload, media_type, extension
    except (requests.RequestException, UnicodeError, ValueError):
        return None
    return None


def download_font_bounded(family, timeout=10):
    """Limit save latency, including DNS, and allow at most one outstanding lookup."""
    if not _lookup_lock.acquire(blocking=False):
        return None
    result = []
    def fetch():
        try:
            result.append(download_font(family))
        finally:
            _lookup_lock.release()
    worker = threading.Thread(target=fetch, name='template-font-lookup', daemon=True)
    try:
        worker.start()
    except Exception:
        _lookup_lock.release()
        raise
    worker.join(timeout)
    return result[0] if result else None


def resolve_model_label(label, timeout=8):
    """Match a classifier label to an exact Google Fonts metadata filename.

    Metadata comes from google/fonts, whose top-level directories identify each
    font's license. A label may be absent or ambiguous; neither is guessed.
    """
    from ..font_classifier import _class_names
    if not isinstance(label, str) or label not in _class_names():
        return None
    family_part = label.split('-', 1)[0].split('[', 1)[0]
    if not re.fullmatch(r'[A-Za-z0-9]{1,120}', family_part):
        return None
    if not _metadata_lock.acquire(blocking=False):
        return None
    deadline = time.monotonic() + max(0, timeout)
    result = []
    def fetch():
        try:
            matches = []
            for directory in ('ofl', 'apache', 'ufl'):
                if time.monotonic() >= deadline:
                    return
                url = f'https://raw.githubusercontent.com/google/fonts/main/{directory}/{family_part.lower()}/METADATA.pb'
                payload = _read(url, 256 * 1024, strict_missing=True)
                if not payload:
                    continue
                content = payload.decode('utf-8')
                name = re.search(r'^name:\s*"([^"\r\n]+)"\s*$', content, re.M)
                license_ = re.search(r'^license:\s*"([^"\r\n]+)"\s*$', content, re.M)
                if not name or not license_ or re.sub(r'[^a-z0-9]', '', name.group(1).lower()) != family_part.lower():
                    return
                if license_.group(1) != {'ofl': 'OFL', 'apache': 'APACHE2', 'ufl': 'UFL'}[directory]:
                    return
                blocks = re.findall(r'^fonts\s*\{(.*?)^\}', content, re.M | re.S)
                exact = []
                for block in blocks:
                    filename = re.search(r'^\s*filename:\s*"([^"\r\n]+)"', block, re.M)
                    style = re.search(r'^\s*style:\s*"(normal|italic)"', block, re.M)
                    weight = re.search(r'^\s*weight:\s*(\d+)', block, re.M)
                    if filename and filename.group(1) == label + '.ttf' and style and weight and 100 <= int(weight.group(1)) <= 900:
                        exact.append({'family': name.group(1), 'weight': int(weight.group(1)),
                                      'style': style.group(1), 'license': license_.group(1)})
                if exact:
                    matches.extend(exact)
                    continue
                # Google may replace static variant files with a variable font.
                # Only map a known model label when its style and weight are
                # explicitly supported by the family's metadata.
                variant = label[len(family_part) + 1:] if label.startswith(family_part + '-') else ''
                parsed = re.fullmatch(r'(Thin|ExtraLight|Light|Regular|Medium|SemiBold|Bold|ExtraBold|Black)?(Italic)?', variant)
                weights = {'Thin': 100, 'ExtraLight': 200, 'Light': 300, 'Regular': 400,
                           'Medium': 500, 'SemiBold': 600, 'Bold': 700, 'ExtraBold': 800, 'Black': 900}
                if not parsed or not variant:
                    continue
                wanted_weight = weights.get(parsed.group(1) or 'Regular')
                wanted_style = 'italic' if parsed.group(2) else 'normal'
                axes = re.findall(r'^axes\s*\{(.*?)^\}', content, re.M | re.S)
                for axis in axes:
                    tag = re.search(r'^\s*tag:\s*"wght"', axis, re.M)
                    lower = re.search(r'^\s*min_value:\s*(\d+(?:\.\d+)?)', axis, re.M)
                    upper = re.search(r'^\s*max_value:\s*(\d+(?:\.\d+)?)', axis, re.M)
                    if not (tag and lower and upper and float(lower.group(1)) <= wanted_weight <= float(upper.group(1))):
                        continue
                    for block in blocks:
                        filename = re.search(r'^\s*filename:\s*"([^"\r\n]+)"', block, re.M)
                        style = re.search(r'^\s*style:\s*"(normal|italic)"', block, re.M)
                        if filename and re.search(r'\[[^\]]*\bwght\b[^\]]*\]\.ttf$', filename.group(1)) and style and style.group(1) == wanted_style:
                            matches.append({'family': name.group(1), 'weight': wanted_weight,
                                            'style': wanted_style, 'license': license_.group(1)})
            if len(matches) == 1:
                result.append(matches[0])
        except (requests.RequestException, UnicodeError, ValueError):
            pass
        finally:
            _metadata_lock.release()
    worker = threading.Thread(target=fetch, name='font-metadata-lookup', daemon=True)
    try:
        worker.start()
    except Exception:
        _metadata_lock.release()
        raise
    worker.join(max(0, timeout))
    return result[0] if result else None
