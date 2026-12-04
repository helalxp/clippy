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
