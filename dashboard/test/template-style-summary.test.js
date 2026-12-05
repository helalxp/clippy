import test from 'node:test';
import assert from 'node:assert/strict';
import { applyLocalBoundary, buildStyleSummary, getStackedSplit, boxesForSplit } from '../src/lib/templateStyleSummary.js';

test('normalizes one vertical split and rejects non-panel geometry', () => {
  const regions = boxesForSplit(29);
  assert.deepEqual(regions, [{x: 0, y: 0, width: 1, height: 0.29}, {x: 0, y: 0.29, width: 1, height: 0.71}]);
  assert.equal(getStackedSplit({kind:'stacked', subject_regions:regions.slice().reverse()}), 29);
  assert.equal(getStackedSplit({kind:'stacked', subject_regions:[regions[0],{...regions[1], x:0.2, width:0.8}]}), null);
  assert.equal(getStackedSplit({kind:'picture_in_picture', subject_regions:regions}), null);
  for (const value of [0, 100, -2, NaN, '29']) assert.throws(() => boxesForSplit(value), RangeError);
});

test('summarizes repeated captions once without exposing recognized words as style', () => {
  const mk = (id, y, role='caption') => ({ id, role, visible_text:'PRIVATE_WORD_'+id, box:{y},
    typography:{ weight:'bold', uppercase:true, alignment:'center', fill_color:'#FFFFFF', outline_color:'#000000', outline_strength:'medium', font_candidates:[{family:'Example Sans'}] } });
  const visual = {text_regions:[mk('1',0.27),mk('2',0.29),mk('logo',0.80,'watermark_text')], transitions:[{id:'a',kind:'cut'},{id:'b',kind:'cut'}]};
  const result = buildStyleSummary(visual);
  assert.equal(result.captions.position, 28);
  assert.deepEqual(result.captions.style, ['Bold','Uppercase','White text','Black outline','Centered']);
  assert.equal(result.cuts, 'Hard cuts suggested');
  assert.equal(result.hook, 'Speech not analyzed');
  assert.ok(!JSON.stringify(result).includes('PRIVATE_WORD'));
  assert.equal(buildStyleSummary(visual,new Map([['text_regions:1',{decision:'rejected'}]])).captions.position,29);
});

test('only uses a measured split on a single stacked layout without mutating raw analysis', () => {
  const measured={top_percent:29,evidence_asset_id:'reference_frame_003'};
  const visual={compositions:[{kind:'stacked',subject_regions:boxesForSplit(45)}]};
  assert.equal(getStackedSplit(applyLocalBoundary(visual,measured).compositions[0]),29);
  assert.equal(getStackedSplit(visual.compositions[0]),45);
  const fullFrame={compositions:[{kind:'single_subject'}]};
  assert.equal(applyLocalBoundary(fullFrame,measured),fullFrame);
  const changing={compositions:[...visual.compositions,...fullFrame.compositions]};
  assert.equal(applyLocalBoundary(changing,measured),changing);
});
test('shows accent colors separately from the main fill and never verifies a guessed font', () => {
  const result=buildStyleSummary({text_regions:[{role:'caption',typography:{
    fill_color:'#ffffff',accent_colors:['#FFFFFF','#00FF00','#ff1345','#00FF00'],
    font_candidates:[{family:'Example Sans'}],
  }}]}).captions;
  assert.deepEqual(result.accents,['#00FF00','#FF1345']);
  assert.equal(result.font,'Example Sans');
  assert.equal(result.fontConfirmed,false);
});

test('does not mistake multiple full-frame shots for multiple layouts', () => {
  const result=buildStyleSummary({compositions:[
    {id:'one',kind:'single_subject',description:'Two people'},
    {id:'two',kind:'single_subject',description:'Wide shot'}
  ]});
  assert.equal(result.layout.description,'Full-frame footage with changing shots');
  assert.equal(result.multipleLayouts,false);
});
test('groups the same caption treatment across varying punch-word colors', () => {
  const mk=fill=>({role:'caption',box:{y:.48},typography:{weight:'bold',fill_color:fill,accent_colors:[]}});
  const result=buildStyleSummary({text_regions:[mk('#FFFFFF'),mk('#00FF00'),mk('#FFFFFF'),mk('#FF1493')]}).captions;
  assert.ok(result.style.includes('White text'));
  assert.deepEqual(result.accents,['#00FF00','#FF1493']);
});

test('reports visible treatment independently of the suggested font family', () => {
  const mk=(style,letter_spacing)=>({role:'caption',box:{y:.48},typography:{
    weight:'bold',font_candidates:[{family:'Example Sans'}],style,letter_spacing,
  }});
  const result=buildStyleSummary({text_regions:[mk('normal','wide'),mk('italic','wide')]}).captions;
  assert.equal(result.font,'Example Sans');
  assert.deepEqual(result.style,['Bold','Upright and italic','Wide letter spacing']);
});
