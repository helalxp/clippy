from PIL import Image, ImageDraw
from io import BytesIO
from template_system.evidence_selection import PASS_LIMITS, select_frames
from template_system.interpretation import InterpretationFrame

def frame(index):
    img=Image.new("RGB",(100,160),"#555555")
    if index % 3 == 1:
        ImageDraw.Draw(img).text((20,70),"GOOD TEXT",fill="white",stroke_width=1,stroke_fill="black")
    out=BytesIO()
    img.save(out,format="PNG")
    return InterpretationFrame(str(index),index*150,"image/png",out.getvalue())

def test_selection_caps_and_uses_caption_detail_across_clip():
    frames=[frame(i) for i in range(24)]
    sets={name:select_frames(frames,name,limit,(1.30,)) for name,limit in PASS_LIMITS.items()}
    assert sum(map(len,sets.values()))==20
    captions=sets["text and graphics"]
    assert [int(f.asset_id) for f in captions]==list(range(1,24,3))
    assert len({f.asset_id for f in sets["motion and timing"]})==8
