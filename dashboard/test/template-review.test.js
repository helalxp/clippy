import { test } from 'node:test';
import assert from 'node:assert/strict';
import { findingsToAccept } from '../src/lib/templateReview.js';

test('saving accepts unreviewed findings and retains explicit decisions and layout choice', () => {
  const report = {overview_evidence: [{}], compositions: [{id:'a'}, {id:'b'}],
    text_regions: [{id:'caption'}, {id:'hook'}], color_palette: [{}, {}], scenes: [{index: 3}]};
  const review = {preferred_composition_id:'b', items:[
    {target_type:'text_regions',target_id:'caption',decision:'rejected'},
    {target_type:'color_palette',target_id:'0',decision:'accepted'}]};
  assert.deepEqual(findingsToAccept(report, review).map(x => `${x.target_type}:${x.target_id}`),
    ['overview:overview','color_palette:1','compositions:b','text_regions:hook','scenes:3']);
});
