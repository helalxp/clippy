import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captionPreviewFile } from '../src/lib/captionPreview.js';

test('caption preview retains the rendered template hook without old captions', () => {
    assert.equal(captionPreviewFile('subtitled_12_hooked_11_clip.mp4', true, false), 'hooked_11_clip.mp4');
    assert.equal(captionPreviewFile('hooked_11_clip.mp4', true, false), 'hooked_11_clip.mp4');
    assert.equal(captionPreviewFile('subtitled_12_clip.mp4', true, false), null);
    assert.equal(captionPreviewFile('subtitled_12_hooked_11_clip.mp4', false, false), null);
    assert.equal(captionPreviewFile('subtitled_12_hooked_11_clip.mp4', true, true), null);
});
