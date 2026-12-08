from PIL import Image, ImageDraw

from template_system.layout_measurement import infer_panel_fit


def _sample(padded=False):
    image = Image.new('RGB', (180, 320), '#112233')
    draw = ImageDraw.Draw(image)
    for y in range(95, 320, 8):
        for x in range(0, 180, 8):
            color = '#cccccc' if ((x // 8 + y // 8) % 2) else '#333333'
            draw.rectangle((x, y, x + 7, y + 7), fill=color)
    if padded:
        draw.rectangle((0, 95, 179, 130), fill='#222222')
        draw.rectangle((0, 280, 179, 319), fill='#222222')
    return image


def test_infers_filled_panel_only_with_repeated_edge_detail():
    assert infer_panel_fit([_sample(), _sample(), _sample()], 29, True) == 'cover'
    assert infer_panel_fit([_sample(True)] * 3, 29, True) == 'contain'
    assert infer_panel_fit([Image.new('RGB', (180, 320))] * 3, 29, True) == 'unknown'
    assert infer_panel_fit([_sample()], 29, True) == 'unknown'


def test_cover_graph_fills_only_content_panel_and_keeps_camera_inside_box():
    from camera_inset import inset_filtergraph
    graph = inset_filtergraph(1920, 1080, 1080, 1920, (0, 0, 432, 320),
                              camera_ratio=.29, camera_on_top=True, content_fit='cover')
    assert 'crop=w=432:h=320:x=0:y=0' in graph
    assert '[sa]crop=w=854:h=1080:x=532:y=0,scale=1080:1364' in graph
    assert '[withcamera][screen]overlay=x=0:y=556' in graph


def test_cover_keeps_centered_full_height_when_camera_overlaps_gameplay_crop():
    from camera_inset import inset_filtergraph
    graph = inset_filtergraph(1920, 1080, 1080, 1920, (800, 0, 432, 320),
                              camera_ratio=.29, camera_on_top=True, content_fit='cover')
    assert '[sa]crop=w=854:h=1080:x=532:y=0,scale=1080:1364' in graph
    assert '[ca]crop=w=432:h=320:x=800:y=0' in graph
    assert '[sa]scale=1080:608[screen]' not in graph
