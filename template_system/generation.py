"""Prepare reference-template settings for a generated clip."""
from dataclasses import dataclass
import os
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Any

from recut import virtual_transcript
from .models import TemplateDocument, TemplateRecipe
from .resolver import resolve_recipe
from .storage import LocalTemplateStorage


@dataclass(frozen=True)
class ReferenceLayout:
    camera_on_top: bool
    camera_ratio: float | None = None
    kind: str = 'camera_above_content'
    pip_corner: str = 'bottom_right'
    pip_width_percent: int = 28
    pip_geometry_defaulted: bool = True
    content_fit: str = 'unknown'


_LAYOUT_NOTES = {
    'The selected template layout is not supported yet; automatic framing was used.',
    'Camera not confidently detected; the full source frame was used.',
    'The camera layout was used where a camera was detected; other scenes use their source layout.',
    'The selected camera layout was not applied because horizontal output keeps the original framing.',
    'The selected camera layout was not applied to this source; its existing framing was retained.',
    'Manual framing overrides the template layout where applied.',
    'The original camera may also remain visible in the gameplay or screen panel.',
    'Picture-in-picture placement uses a default; adjust it in template review.',
    'Two speakers were not confidently detected; the full source frame was used.',
    'Two speakers were not confidently detected in every scene; other scenes retain their source layout.',
    'The two-speaker layout was not applied to this source; its existing framing was retained.',
}


def update_layout_note(application, layout, ranges, output_format, *, manual=False):
    """Replace stale layout notes after generation or a source-based recut."""
    legacy = 'The accepted multi-region or unknown composition is not converted into a layout recipe.'
    applied = 'The selected layout was applied; other reference compositions may not be represented.'
    warnings = [legacy if w == applied else w for w in application.get('warnings', []) if w not in _LAYOUT_NOTES]
    application.pop('layout_adaptation', None)
    kind = layout.kind if layout else None
    note = None
    if layout and manual:
        note = 'Manual framing overrides the template layout where applied.'
        application['layout_adaptation'] = 'manual'
    elif kind and kind not in {'camera_above_content', 'camera_below_content', 'full_frame', 'two_speakers_stacked', 'two_speakers_side_by_side', 'picture_in_picture'}:
        note = 'The selected template layout is not supported yet; automatic framing was used.'
        application['layout_adaptation'] = 'unsupported'
    elif kind in {'two_speakers_stacked', 'two_speakers_side_by_side'}:
        names = [row.get('layout') for row in ranges or []]
        split_count = names.count('split' if kind == 'two_speakers_stacked' else 'side_by_side')
        application['layout_adaptation'] = 'two_speakers' if split_count else 'source_layout'
        if split_count and split_count < len(names):
            note = 'Two speakers were not confidently detected in every scene; other scenes retain their source layout.'
        elif not split_count and names and all(name == 'wide' for name in names):
            note = 'Two speakers were not confidently detected; the full source frame was used.'
        elif not split_count:
            note = 'The two-speaker layout was not applied to this source; its existing framing was retained.'
    elif kind in {'camera_above_content', 'camera_below_content', 'picture_in_picture'}:
        if kind == 'picture_in_picture' and layout.pip_geometry_defaulted:
            warnings.append('Picture-in-picture placement uses a default; adjust it in template review.')
        names = [row.get('layout') for row in ranges or []]
        inset_count = names.count('picture_in_picture' if kind == 'picture_in_picture' else 'inset')
        if output_format == 'horizontal':
            note = 'The selected camera layout was not applied because horizontal output keeps the original framing.'
            application['layout_adaptation'] = 'source_layout'
        elif inset_count:
            application['layout_adaptation'] = 'camera_and_screen'
            if kind == 'picture_in_picture' or layout.content_fit != 'cover':
                warnings.append('The original camera may also remain visible in the gameplay or screen panel.')
            if kind != 'picture_in_picture':
                fallback = ('Gameplay is cropped to fill the panel; edge HUD may be cropped.'
                            if layout.content_fit == 'cover' else
                            'The full source is retained to protect gameplay and HUD; the original camera may remain visible and unused space may be blurred.')
                if fallback not in warnings:
                    warnings.append(fallback)
            if inset_count < len(names):
                note = 'The camera layout was used where a camera was detected; other scenes use their source layout.'
        elif names and all(name == 'wide' for name in names):
            note = 'Camera not confidently detected; the full source frame was used.'
            application['layout_adaptation'] = 'source_layout'
        else:
            note = 'The selected camera layout was not applied to this source; its existing framing was retained.'
            application['layout_adaptation'] = 'source_layout'
    if note:
        warnings.append(note)
    if application.get('layout_adaptation') in {'camera_and_screen', 'two_speakers'}:
        if legacy in warnings:
            warnings = [item for item in warnings if item != legacy]
            warnings.append(applied)
    application['warnings'] = warnings


def persist_generated_clip(metadata_path, clip_index: int, clip: dict, lock):
    """Commit one ready clip without replacing another worker's metadata."""
    path = Path(metadata_path)
    with lock:
        metadata = json.loads(path.read_text(encoding='utf-8'))
        clips = metadata.get('shorts')
        if not isinstance(clips, list) or not 0 <= clip_index < len(clips):
            raise ValueError('Generated clip metadata is missing.')
        clips[clip_index] = dict(clip)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             prefix='.clip-metadata-', suffix='.tmp', delete=False) as handle:
                temp_name = handle.name
                json.dump(metadata, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)


def apply_saved_font_estimates(storage: LocalTemplateStorage, template: TemplateDocument):
    """Use accepted archived font estimates for older drafts that omitted them."""
    if template.origin.kind != 'reference_video' or not any(a.id == 'reference_report' for a in template.assets):
        return template, ()
    _, path = storage.get_asset(template.id, 'reference_report')
    archive = json.loads(path.read_text(encoding='utf-8'))
    accepted = {item.get('target_id') for item in archive.get('review', {}).get('items', [])
                if item.get('target_type') == 'text_regions' and item.get('decision') == 'accepted'}
    existing_claims = {claim.property_path for claim in (template.interpretation.claims if template.interpretation else [])}
    rank = {'uncertain': 0, 'low': 1, 'medium': 2, 'high': 3}
    choices: dict[str, list[tuple[str, str]]] = {'captions': [], 'hook': []}
    for item in archive.get('reviewed_report', {}).get('text_regions', []):
        group = {'caption': 'captions', 'hook': 'hook'}.get(item.get('role'))
        if not group or item.get('id') not in accepted:
            continue
        candidates = (item.get('typography') or {}).get('font_candidates') or []
        valid = [entry for entry in candidates if isinstance(entry, dict) and isinstance(entry.get('family'), str)
                 and entry['family'].strip()]
        if valid:
            best = max(valid, key=lambda entry: rank.get(entry.get('confidence'), 0))
            choices[group].append((best['family'].strip(), str(item['id'])))
    recipe = template.recipe.model_dump(mode='python')
    warnings = []
    for group, candidates in choices.items():
        if (not candidates or f'{group}.font_family' in existing_claims
                or recipe[group]['font_asset_id'] or recipe[group]['font_family'] != 'Arial'):
            continue
        families = {family for family, _ in candidates}
        if len(families) != 1:
            warnings.append(f'Accepted {group} findings disagree on the font; the default was kept.')
            continue
        family = candidates[0][0]
        recipe[group]['font_family'] = family
        for _, finding_id in candidates:
            warnings.append(f"Finding {finding_id} uses estimated font '{family}'; the exact reference font is not confirmed.")
    if warnings:
        template = template.model_copy(update={'recipe': TemplateRecipe.model_validate(recipe)})
    return template, tuple(warnings)


def apply_saved_hook_style(storage: LocalTemplateStorage, template: TemplateDocument):
    """Recover accepted hook styling omitted by older reference drafts."""
    omitted = any('hook finding' in item.lower() and 'not enabled' in item.lower()
                  for item in template.analysis.limitations)
    if (template.origin.kind != 'reference_video' or template.recipe.hook.enabled or not omitted
            or not any(asset.id == 'reference_report' for asset in template.assets)):
        return template, ()
    from .interpretation import synthesize_draft_recipe
    from .reference_drafts import _compile_interpretation
    from .reference_report import ReferenceStyleReport
    from .reviews import ReviewDocument

    _, path = storage.get_asset(template.id, 'reference_report')
    archive = json.loads(path.read_text(encoding='utf-8'))
    report = ReferenceStyleReport.model_validate(archive['reviewed_report'])
    review = ReviewDocument.model_validate(archive['review'])
    interpretation, _ = _compile_interpretation(report, review)
    hook_claims = [claim for claim in interpretation.claims if claim.property_path.startswith('hook.')]
    if not any(claim.property_path == 'hook.enabled' and claim.value is True for claim in hook_claims):
        return template, ()
    hook_interpretation = interpretation.model_copy(update={'claims': hook_claims})
    recipe = synthesize_draft_recipe(template.recipe, hook_interpretation).recipe
    return template.model_copy(update={'recipe': recipe}), (
        'The accepted hook style was recovered from the saved reference; its words come from the generated clip.',)


def _saved_content_fit(storage, template, archive, selected):
    if selected.get('kind') not in ('camera_above_content', 'camera_below_content'):
        return 'unknown'
    for value in (selected.get('content_fit'), archive.get('content_fit')):
        if value in ('cover', 'contain'):
            return value

    # Recover the presentation of older references without modifying the library.
    from PIL import Image
    from .layout_measurement import infer_panel_fit
    images = []
    for asset in sorted(template.assets, key=lambda asset: asset.id):
        if not re.fullmatch(r'reference_frame_[0-9]{3}', asset.id):
            continue
        try:
            _, path = storage.get_asset(template.id, asset.id)
            with Image.open(path) as image:
                images.append(image.convert('RGB'))
        except (OSError, LookupError):
            continue
        if len(images) == 12:
            break
    fit = infer_panel_fit(images, selected.get('top_percent'),
                          selected['kind'] == 'camera_above_content')
    return 'contain' if fit == 'contain' else 'cover'


def read_reference_layout(storage: LocalTemplateStorage, template_id: str) -> ReferenceLayout | None:
    """Read an explicitly accepted stacked camera/screen layout from the archive."""
    template = storage.get(template_id)
    if not any(asset.id == "reference_report" for asset in template.assets):
        return None
    _, path = storage.get_asset(template_id, "reference_report")
    archive = json.loads(path.read_text(encoding="utf-8"))
    from .layout_catalog import suggested_layout
    selected = suggested_layout(archive.get("reviewed_report", {}), archive.get("review", {}))
    if isinstance(selected, dict):
        kind = selected.get("kind")
        if kind in {"camera_above_content", "camera_below_content", "full_frame",
                    "picture_in_picture", "two_speakers_stacked", "two_speakers_side_by_side", "custom"}:
            top = selected.get("top_percent")
            ratio = None
            if kind in {"camera_above_content", "camera_below_content"} and type(top) is int and 5 <= top <= 95:
                ratio = (top if kind == "camera_above_content" else 100 - top) / 100
            corner = selected.get('pip_corner')
            width = selected.get('pip_width_percent')
            defaulted = corner is None or width is None
            if corner not in {'top_left', 'top_right', 'bottom_left', 'bottom_right'}:
                corner = 'bottom_right'
                defaulted = True
            if type(width) is not int or not 20 <= width <= 45:
                width = 28
                defaulted = True
            return ReferenceLayout(camera_on_top=kind == "camera_above_content", camera_ratio=ratio,
                                   kind=kind, pip_corner=corner, pip_width_percent=width,
                                   pip_geometry_defaulted=defaulted,
                                   content_fit=_saved_content_fit(storage, template, archive, selected))
    accepted = {item.get("target_id") for item in archive.get("review", {}).get("items", [])
                if item.get("target_type") == "compositions" and item.get("decision") == "accepted"}
    compositions = [item for item in archive.get("reviewed_report", {}).get("compositions", [])
                    if item.get("id") in accepted]
    preferred = archive.get("review", {}).get("preferred_composition_id")
    if preferred is not None:
        compositions = [item for item in compositions if item.get("id") == preferred]
    # Older archives lacked a confidence field. Do not let the compatibility
    # parser override a modern uncertain or ambiguous catalog assessment.
    if len(compositions) != 1 or compositions[0].get("confidence") is not None:
        return None
    camera = r"(?:camera|webcam|facecam|streamer|presenter|speaker)"
    screen = r"(?:gameplay|game|screen|content|footage)"
    for composition in compositions:
        if composition.get("id") not in accepted or composition.get("kind") not in {"stacked", "split_screen"}:
            continue
        regions = composition.get("subject_regions") or []
        description = str(composition.get("description", "")).lower()
        above = bool(re.search(rf"{camera}[^,.;]{{0,45}}(?:above|over|on top of)\s+(?:the\s+)?{screen}", description)
                     or re.search(rf"{camera}[^,.;]{{0,25}}(?:on|at|in)\s+(?:the\s+)?(?:top|upper)\b", description)
                     or re.search(rf"(?:top|upper)[^,.;]{{0,30}}{camera}", description)
                     or re.search(rf"{screen}[^,.;]{{0,45}}(?:below|under|beneath)\s+(?:the\s+)?{camera}", description))
        below = bool(re.search(rf"{camera}[^,.;]{{0,45}}(?:below|under|beneath)\b", description)
                     or re.search(rf"{camera}[^,.;]{{0,25}}(?:on|at|in)\s+(?:the\s+)?(?:bottom|lower)\b", description)
                     or re.search(rf"(?:bottom|lower)[^,.;]{{0,30}}{camera}", description)
                     or re.search(rf"{screen}[^,.;]{{0,45}}(?:above|over|on top of)\s+(?:the\s+)?{camera}", description))
        if above == below:
            continue
        ratio = None
        if len(regions) >= 2:
            try:
                ordered = sorted(regions, key=lambda box: float(box["y"]))
                height = float(ordered[0 if above else -1]["height"])
                if 0.1 <= height <= 0.75:
                    ratio = height
            except (KeyError, TypeError, ValueError):
                pass
        kind = 'camera_above_content' if above else 'camera_below_content'
        selected = {'kind': kind, 'top_percent': None}
        if ratio is not None:
            selected['top_percent'] = round((ratio if above else 1 - ratio) * 100)
        return ReferenceLayout(camera_on_top=above, camera_ratio=ratio, kind=kind,
                               content_fit=_saved_content_fit(storage, template, archive, selected))
    return None


def snapshot_template(storage: LocalTemplateStorage, template_id: str,
                      revision: int, job_dir) -> LocalTemplateStorage:
    """Copy the chosen revision and verified assets into the job's own library."""
    template = storage.get(template_id)
    if template.revision != revision:
        raise ValueError("The selected template revision has changed; select it again.")
    assets = {}
    for asset in template.assets:
        _, path = storage.get_asset(template_id, asset.id)
        assets[asset.id] = path.read_bytes()
    snapshot = LocalTemplateStorage(job_dir / "templates")
    snapshot.create(template, asset_payloads=assets)
    return snapshot


@dataclass(frozen=True)
class ClipTemplatePlan:
    recipe: TemplateRecipe
    transcript: dict[str, Any]
    warnings: tuple[str, ...]


def prepare_clip_template(template: TemplateDocument, transcript: dict, start: float,
                          end: float, hook_text: str) -> ClipTemplatePlan:
    if end <= start:
        raise ValueError("clip end must be after its start")
    warnings = list(template.analysis.limitations)
    overrides: dict[str, Any] = {}
    clip_transcript = virtual_transcript(transcript, [{"start": start, "end": end}])
    if template.recipe.transitions:
        overrides["transitions"] = []
        warnings.append("Reference transitions are not supported and were omitted.")
    if template.recipe.rhythm != TemplateRecipe().rhythm:
        overrides["rhythm"] = TemplateRecipe().rhythm.model_dump(mode="python")
        warnings.append("Reference pacing is not applied to generated clips yet.")
    duration = end - start
    for feature in ("effects", "motion"):
        segments = getattr(template.recipe, feature)
        kept = [item.model_dump(mode="python") for item in segments if item.start_seconds < duration]
        if len(kept) != len(segments):
            overrides[feature] = kept
            warnings.append(f"Template {feature} outside this clip were omitted.")
    effects = overrides.get("effects", [item.model_dump(mode="python") for item in template.recipe.effects])
    for effect in effects:
        if (effect["zoom"] != 1 or effect["center_x"] != 0.5 or effect["center_y"] != 0.5
                or effect["brightness"] > 2 or effect["contrast"] > 2):
            effect.update(zoom=1, center_x=0.5, center_y=0.5,
                          brightness=min(effect["brightness"], 2), contrast=min(effect["contrast"], 2))
            overrides["effects"] = effects
            warnings.append("Unsupported effect zoom or color strength was approximated.")
    if template.recipe.captions.enabled:
        words = [word for segment in clip_transcript["segments"] for word in segment["words"]]
        if not words:
            overrides["captions"] = {"enabled": False}
            warnings.append("Template captions omitted because this clip has no timed speech.")
    if template.recipe.hook.enabled:
        text = (hook_text or "").strip()[:240]
        if text:
            overrides["hook"] = {"text": text}
            if template.recipe.hook.start_seconds >= duration:
                overrides["hook"]["start_seconds"] = 0.0
                warnings.append("Template hook timing was moved to the start of this shorter clip.")
        else:
            overrides["hook"] = {"enabled": False, "text": ""}
            warnings.append("Template hook omitted because this clip has no generated hook text.")
    resolved = resolve_recipe(template=template.recipe, clip_overrides=overrides)
    return ClipTemplatePlan(resolved.recipe, clip_transcript, tuple(warnings))


@dataclass(frozen=True)
class GeneratedLayers:
    output_path: Path
    hook_path: Path | None
    metadata: dict[str, Any]
    warnings: tuple[str, ...]


def watermark_clean_base(source_path, watermark_path, watermarker):
    """Put a custom watermark below captions, preserving the unmarked base."""
    source = Path(source_path)
    marked = watermarker(str(source), str(watermark_path))
    if not marked:
        raise RuntimeError("Could not apply the selected custom watermark.")
    backup = source.with_name(f"template_unmarked_{time.time_ns()}_{source.name}")
    os.replace(source, backup)
    try:
        os.replace(marked, source)
    except Exception:
        os.replace(backup, source)
        raise


def caption_style_for_editor(caption: dict[str, Any], canvas: dict[str, Any] | None = None) -> dict[str, Any]:
    """Translate the generated ASS look into the existing clip editor contract."""
    font_size = max(10, round(caption["font_size_ratio"] * 288))
    max_chars = max(6, min(40, round(16 * caption["max_lines"] * 0.035 / caption["font_size_ratio"])))
    margin_v = None
    if canvas is not None:
        margin_v = (round(canvas['safe_top'] * 288) if caption['position'] == 'top'
                    else round(canvas['safe_bottom'] * 288) if caption['position'] == 'bottom' else 0)
    style = {
        "style": "karaoke", "position": caption["position"], "font_size": font_size,
        "font_name": caption["font_family"], "font_color": caption["font_color"],
        "border_color": caption["outline_color"], "border_width": round(caption["outline_ratio"] * 288),
        "bg_color": "#000000", "bg_opacity": 0.0,
        "highlight_color": caption["highlight_color"] if caption["word_highlight"] else caption["font_color"],
        "effect": "pop" if caption["word_highlight"] else "none", "base_opacity": 1.0,
        "uppercase": caption["uppercase"], "reveal": caption["reveal_by_word"],
        "shadow": round(caption["shadow_ratio"] * 288), "max_chars": max_chars, "max_duration": 1.4,
        "margin_v": margin_v,
    }
    x, y = caption.get("anchor_x", 0.5), caption.get("anchor_y", 0.82)
    if canvas and (caption["position"] == "custom" or x != 0.5 or y != 0.82):
        style["anchor"] = [x, y]
        style["canvas_aspect"] = canvas["width"] / canvas["height"]
    return style


def render_generated_layers(storage: LocalTemplateStorage, template_id: str, source_path,
                            transcript: dict, start: float, end: float, hook_text: str, *,
                            recipe_override: dict[str, Any] | None = None,
                            render_visuals: bool = True, render_hook: bool = True,
                            render_captions: bool = True, base_processor=None,
                            background_applied: bool = False) -> GeneratedLayers:
    """Keep the template's visual, hook and caption layers separately editable."""
    from .analysis import probe_media
    from .service import TemplateApplicationService

    source = Path(source_path)
    template = storage.get(template_id)
    estimated_font_warnings = ()
    hook_warnings = ()
    if recipe_override is not None:
        template = template.model_copy(update={"recipe": TemplateRecipe.model_validate(recipe_override)})
    else:
        template, hook_warnings = apply_saved_hook_style(storage, template)
        template, estimated_font_warnings = apply_saved_font_estimates(storage, template)
    plan = prepare_clip_template(template, transcript or {}, start, end, hook_text)
    probe = probe_media(source)
    recipe = plan.recipe.model_dump(mode="python")
    recipe["canvas"].update(width=probe.width, height=probe.height)
    recipe["framing"] = {"mode": "cover", "anchor_x": 0.5, "anchor_y": 0.5,
                         "subject_tracking": False}
    warnings = list(plan.warnings)
    for group, label in (("captions", "Caption"), ("hook", "Hook")):
        style = recipe[group]
        if style["enabled"] and (style.get("font_asset_id") or "").startswith("google_font_"):
            warnings.append(f"{label} font '{style['font_family']}' was downloaded; its appearance may differ from the reference.")
    if hook_warnings:
        warnings = [item for item in warnings if not ('hook finding' in item.lower() and 'not enabled' in item.lower())]
        warnings.extend(hook_warnings)
    for warning in estimated_font_warnings:
        match = re.match(r'Finding (.+?) uses estimated font', warning)
        if match:
            warnings = [item for item in warnings if not (
                item.startswith(f'Finding {match.group(1)} has visual font candidates')
                and 'no font family was applied' in item)]
        warnings.append(warning)
    from .adapters.font_lookup import windows_font
    font_uses = []
    if recipe["captions"]["enabled"] and not recipe["captions"]["font_asset_id"]:
        font_uses.append(("Caption", recipe["captions"]))
    if recipe["hook"]["enabled"] and not recipe["hook"]["font_asset_id"]:
        font_uses.append(("Hook", recipe["hook"]))
    font_uses.extend(("Overlay", item) for item in recipe["overlays"]
                     if item["kind"] == "text" and not item["font_asset_id"])
    for label, text_style in font_uses:
        family = text_style["font_family"]
        font_path, fallback = windows_font(family)
        if fallback:
            if font_path is None:
                raise RuntimeError(f"{label} font '{family}' and the bundled fallback are unavailable.")
            text_style["font_family"] = 'Montserrat'
            warnings.append(f"{label} font '{family}' was unavailable; Montserrat ExtraBold was used instead.")
    reference_background = dict(recipe["background"])
    if recipe["background"]["mode"] != "original" and not background_applied:
        warnings.append("The source-aware layout determined the background; the template background was not applied.")
    recipe["background"] = TemplateRecipe().background.model_dump(mode="python")
    service = TemplateApplicationService(storage)
    stamp = str(time.time_ns())
    created: list[Path] = []
    stage_results = []
    base = source
    staged_base = source.with_name(f"templatebase_{stamp}_{source.name}")
    hook_path = None

    def supported_stage(stage):
        from .capabilities import check_compatibility
        report = check_compatibility(TemplateRecipe.model_validate(stage), "python_ffmpeg")
        if any(item.feature == "safe_area" for item in report.unsupported):
            defaults = TemplateRecipe().canvas
            stage = {**stage, "canvas": {**stage["canvas"],
                "safe_top": defaults.safe_top, "safe_right": defaults.safe_right,
                "safe_bottom": defaults.safe_bottom, "safe_left": defaults.safe_left}}
            warnings.append("The template safe area was approximated for one or more layers.")
        return stage

    try:
        if render_visuals and (recipe["effects"] or recipe["motion"] or recipe["overlays"]):
            visual = {**recipe, "captions": {**recipe["captions"], "enabled": False},
                      "hook": {**recipe["hook"], "enabled": False}}
            stage_results.append(service.apply(template_id, source, staged_base,
                                              clip_overrides=supported_stage(visual), allow_approximate=True))
            created.append(staged_base)
            base = staged_base
        if base_processor:
            base_processor(base)
        text_base = {**recipe, "effects": [], "motion": [], "overlays": []}
        if render_hook and recipe["hook"]["enabled"]:
            hook_path = source.with_name(f"hooked_{stamp}_{source.name}")
            hook_recipe = {**text_base, "captions": {**recipe["captions"], "enabled": False}}
            stage_results.append(service.apply(template_id, base, hook_path,
                                              clip_overrides=supported_stage(hook_recipe), allow_approximate=True))
            created.append(hook_path)
            base = hook_path
        if render_captions and recipe["captions"]["enabled"]:
            import layout_ranges
            suffix = hook_path.name if hook_path else source.name
            caption_path = source.with_name(f"subtitled_{stamp}_{suffix}")
            caption_recipe = {**text_base, "hook": {**recipe["hook"], "enabled": False}}
            caption_recipe = supported_stage(caption_recipe)
            stage_results.append(service.apply(template_id, base, caption_path,
                clip_overrides=caption_recipe, caption_transcript=plan.transcript,
                caption_split_ranges=layout_ranges.split_ranges(layout_ranges.read(str(source))),
                allow_approximate=True))
            recipe["canvas"] = caption_recipe["canvas"]
            created.append(caption_path)
            base = caption_path
        if staged_base in created:
            backup = source.with_name(f"template_original_{stamp}_{source.name}")
            os.replace(source, backup)
            try:
                os.replace(staged_base, source)
            except Exception:
                os.replace(backup, source)
                raise
            created.remove(staged_base)
            if base == staged_base:
                base = source
        for result in stage_results:
            warnings.extend(item.explanation for item in result.render.compatibility.approximate)
        metadata = {
            "template_id": template.id, "template_name": template.name,
            "template_revision": template.revision, "resolved_recipe": recipe,
            "reference_background": reference_background,
            "warnings": list(dict.fromkeys(warnings)),
        }
        return GeneratedLayers(base, hook_path, metadata, tuple(dict.fromkeys(warnings)))
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
