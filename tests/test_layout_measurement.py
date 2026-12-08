from types import SimpleNamespace
from PIL import Image, ImageDraw
from template_system.layout_measurement import horizontal_boundary

def write_samples(tmp_path, boundaries):
    result=[]
    for i,y in enumerate(boundaries):
        img=Image.new("RGB",(144,192),(230,230,230))
        ImageDraw.Draw(img).rectangle((0,y,143,191),fill=(20+i,20+i,20+i))
        ImageDraw.Draw(img).rectangle((25+i,70,50+i,86),fill=(100,15,20))
        f=f"frame-{i}.png"
        img.save(tmp_path/f)
        result.append(SimpleNamespace(relative_path=f))
    return result

def test_detects_persistent_boundary(tmp_path):
    estimate=horizontal_boundary(write_samples(tmp_path,[56]*7),tmp_path)
    assert estimate["top_percent"]==29
    assert estimate["supporting_frames"]==7

def test_abstains_on_shifting_boundaries(tmp_path):
    assert horizontal_boundary(write_samples(tmp_path,[48,62,76,90,109,123,139]),tmp_path) is None


def test_detects_seam_with_weaker_persistent_game_horizon(tmp_path):
    samples = []
    for index in range(8):
        image = Image.new('RGB', (144, 192), (20, 20, 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 56, 143, 191), fill=(45, 45, 45))
        draw.rectangle((0, 119, 143, 191), fill=(63, 63, 63))
        path = tmp_path / f'frame-{index}.png'
        image.save(path)
        samples.append(SimpleNamespace(relative_path=path.name))
    assert horizontal_boundary(samples, tmp_path)['top_percent'] == 29


def test_abstains_when_two_persistent_boundaries_are_similarly_strong(tmp_path):
    samples = []
    for index in range(8):
        image = Image.new('RGB', (144, 192), (20, 20, 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 56, 143, 191), fill=(45, 45, 45))
        draw.rectangle((0, 119, 143, 191), fill=(69, 69, 69))
        path = tmp_path / f'frame-{index}.png'
        image.save(path)
        samples.append(SimpleNamespace(relative_path=path.name))
    assert horizontal_boundary(samples, tmp_path) is None


def test_old_report_boundary_is_backfilled_from_intact_evidence_without_mutation(tmp_path):
    import hashlib
    from template_system.layout_measurement import report_with_boundary
    samples = write_samples(tmp_path, [56]*7)
    reported = [{'asset_id': f'reference_frame_{i:03d}',
                 'sha256': hashlib.sha256((tmp_path / sample.relative_path).read_bytes()).hexdigest()}
                for i, sample in enumerate(samples, 1)]
    report = {'deterministic': {'samples': reported}}
    store = SimpleNamespace(evidence_path=lambda _job, asset: tmp_path / samples[int(asset[-3:])-1].relative_path)
    enriched = report_with_boundary(store, 'job', report)
    assert enriched['deterministic']['horizontal_boundary']['top_percent'] == 29
    assert 'horizontal_boundary' not in report['deterministic']
    (tmp_path / samples[0].relative_path).write_bytes(b'tampered')
    assert report_with_boundary(store, 'job', report) == report
