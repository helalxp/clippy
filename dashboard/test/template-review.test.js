import { test } from 'node:test';
import assert from 'node:assert/strict';
import { findingsToAccept } from '../src/lib/templateReview.js';

test('saving accepts only supported editing settings and retains explicit review decisions', () => {
  const report = {overview_evidence: [{}], compositions: [{id:'a'}, {id:'b'}],
    text_regions: [{id:'caption',role:'caption'}, {id:'caption2',role:'caption'}, {id:'hook',role:'hook',confidence:'high'}, {id:'logo',role:'watermark_text'}], color_palette: [{}, {}], scenes: [{index: 3}]};
  const review = {preferred_composition_id:'b', items:[
    {target_type:'text_regions',target_id:'caption',decision:'rejected'},
    {target_type:'color_palette',target_id:'0',decision:'accepted'}]};
  assert.deepEqual(findingsToAccept(report, review).map(x => `${x.target_type}:${x.target_id}`),
    ['compositions:b','text_regions:caption2','text_regions:hook']);
});
