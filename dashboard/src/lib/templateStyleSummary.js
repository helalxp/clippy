function near(a, b) { return typeof a === 'number' && Math.abs(a-b) < 0.025; }

export function getStackedSplit(finding) {
  if (!['stacked','split_screen','picture_in_picture'].includes(finding?.kind) || finding.subject_regions?.length !== 2) return null;
  const [top, bottom] = [...finding.subject_regions].sort((a,b) => a.y-b.y);
  if (![top,bottom].every(b => near(b.x,0) && near(b.width,1) && Number.isFinite(b.height))) return null;
  if (!near(top.y,0) || !near(top.height,bottom.y) || !near(bottom.y+bottom.height,1)) return null;
  const percent = Math.round(bottom.y * 100);
  return percent >= 5 && percent <= 95 ? percent : null;
}

export function boxesForSplit(percent) {
  if (!Number.isInteger(percent) || percent < 5 || percent > 95) throw new RangeError('Choose a split between 5% and 95%.');
  const ratio = percent / 100;
  return [{x:0,y:0,width:1,height:ratio},{x:0,y:ratio,width:1,height:(100-percent)/100}];
}

export function catalogChoice(kind, activeLayout, measuredSplit) {
  if (!kind) return null;
  let top_percent = null;
  if (kind === 'two_speakers_stacked') top_percent = 50;
  if (kind === 'camera_above_content' || kind === 'camera_below_content') {
    const min = kind === 'camera_above_content' ? 10 : 25;
    const max = kind === 'camera_above_content' ? 75 : 90;
    const previous = ['camera_above_content', 'camera_below_content'].includes(activeLayout?.kind)
      ? activeLayout?.top_percent : null;
    top_percent = [previous, measuredSplit].find(n => Number.isInteger(n) && n >= min && n <= max) ?? 50;
  }
  return {kind, top_percent, ...(kind === 'picture_in_picture' ? {pip_corner:'bottom_right', pip_width_percent:28} : {})};
}

export function buildStyleSummary(visual, review = new Map(), preferredLayoutId = null) {
  const kept = (key, items) => (items || []).filter(item => review.get(key+':'+item.id)?.decision !== 'rejected');
  const observedCompositions = kept('compositions',visual?.compositions);
  // Shot size or a different person in the same full frame is not a layout change.
  const fullFrameShots = observedCompositions.filter(x=>x.kind==='single_subject');
  const compositions = fullFrameShots.length > 1
    ? [...observedCompositions.filter(x=>x.kind!=='single_subject'), {
        ...(fullFrameShots.find(x=>x.id===preferredLayoutId) || fullFrameShots[0]),
        description:'Full-frame footage with changing shots',
      }]
    : observedCompositions.map(x=>x.kind==='single_subject' ? {...x, description:'Full-frame footage'} : x);
  const captions = kept('text_regions',visual?.text_regions).filter(r => r.role==='caption');
  const groups = new Map();
  for (const caption of captions) {
    const t = caption.typography || {};
    const key = [t.weight,t.uppercase,t.alignment,t.outline_color,t.outline_strength,Math.round((caption.box?.y || 0)*10)].join('|');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(caption);
  }
  const dominant = [...groups.values()].sort((a,b)=>b.length-a.length)[0];
  const fillCounts = new Map();
  for (const caption of dominant || []) {
    const value = caption.typography?.fill_color?.toUpperCase();
    if (value) fillCounts.set(value, (fillCounts.get(value) || 0) + 1);
  }
  const baseFill = [...fillCounts].sort((a,b)=>b[1]-a[1])[0]?.[0];
  const t = dominant?.find(c=>c.typography?.fill_color?.toUpperCase()===baseFill)?.typography
    || dominant?.[0]?.typography || {};
  const positions = (dominant || []).map(r=>r.box?.y).filter(Number.isFinite).sort((a,b)=>a-b);
  const mid = Math.floor(positions.length/2);
  const position = positions.length ? Math.round((positions.length % 2 ? positions[mid] : (positions[mid-1]+positions[mid])/2)*100) : null;
  const color = (value) => ({'#FFFFFF':'White','#000000':'Black'})[value?.toUpperCase()] || value;
  const font = dominant?.find(c=>c.human_font_family)?.human_font_family;
  const candidate = dominant?.map(c => c.local_font_family?.trim()).find(family => family && family.toLowerCase() !== 'unknown') || (dominant || []).flatMap(c => c.font_candidates || c.typography?.font_candidates || []).map(x=>x.family || x.font_family || x.name).find(Boolean);
  const accents = [...new Set((dominant || []).flatMap(({typography={}}) =>
    [typography.highlight_color, ...(typography.accent_colors || []), typography.fill_color]).filter(Boolean).map(v=>v.toUpperCase()))]
    .filter(v=>v!==t.fill_color?.toUpperCase()).map(color);
  const forms = new Set((dominant || []).map(c=>c.typography?.style));
  const slanted = forms.has('italic') || forms.has('oblique');
  const spacing = new Set((dominant || []).map(c=>c.typography?.letter_spacing));
  const variation = [
    slanted && (forms.has('normal') ? 'Upright and italic' : 'Italic'),
    spacing.has('wide') && (spacing.has('tight') ? 'Mixed letter spacing' : 'Wide letter spacing'),
    !spacing.has('wide') && spacing.has('tight') && 'Tight letter spacing',
  ].filter(Boolean);
  const styles = [t.weight && t.weight !== 'unknown' && (t.weight[0].toUpperCase()+t.weight.slice(1)),t.uppercase && 'Uppercase',t.fill_color && color(t.fill_color)+' text',t.outline_color && t.outline_strength!=='none' && color(t.outline_color)+' outline',t.alignment==='center' && 'Centered',t.alignment==='left' && 'Left-aligned',t.alignment==='right' && 'Right-aligned'].filter(Boolean);
  const transitions = kept('transitions',visual?.transitions);
  return {
    layout: compositions.find(c=>c.id===preferredLayoutId) || (compositions.length===1 ? compositions[0] : null),
    layouts: compositions,
    multipleLayouts: compositions.length > 1,
    captions: dominant ? {style: [...styles, ...variation], position, accents, font: font || candidate || null, fontConfirmed: Boolean(font)} : null,
    hook: kept('text_regions',visual?.text_regions).some(r => r.role==='hook') ? 'On-screen hook suggested; speech not analyzed' : 'Speech not analyzed',
    cuts: transitions.length ? (transitions.every(t=>t.kind==='cut') ? 'Hard cuts suggested' : 'Mixed or uncertain transitions') : 'No cuts confirmed',
  };
}

// A pixel seam supplies the geometry, not the semantic layout label.
// Don't declare a split in a full-frame shot, or flatten changing layouts.
export function applyLocalBoundary(visual, boundary) {
  const percent = boundary?.top_percent;
  if (!Number.isInteger(percent) || percent < 18 || percent > 82 ||
      visual?.compositions?.length !== 1 ||
      (visual.compositions[0].kind !== 'stacked' && getStackedSplit(visual.compositions[0]) === null)) return visual;
  const composition = visual.compositions[0];
  return {...visual, compositions:[{
    ...composition, subject_regions:boxesForSplit(percent), measured_boundary:boundary,
  }]};
}

const savedLayoutNames = {
  full_frame: 'Full-frame footage', camera_above_content: 'Camera above gameplay or screen',
  camera_below_content: 'Camera below gameplay or screen', picture_in_picture: 'Picture-in-picture',
  two_speakers_stacked: 'Two speakers stacked', two_speakers_side_by_side: 'Two speakers side by side',
  custom: 'Custom layout',
};

export const layoutPresetOptions = Object.entries(savedLayoutNames)
  .filter(([kind]) => kind !== 'custom');

export function buildSavedTemplateSummary(template) {
  const value = template?.saved_layout;
  const label = value && Object.hasOwn(savedLayoutNames, value.kind) ? savedLayoutNames[value.kind] : null;
  const percent = value?.top_percent;
  const captions = template?.recipe?.captions;
  const layout = label ? {
    label,
    split: Number.isInteger(percent) && percent > 0 && percent < 100 ? percent + '% top / ' + (100 - percent) + '% bottom' : null,
    fit: value.content_fit === 'cover' ? 'Fill with a centered side crop' : value.content_fit === 'contain' ? 'Keep full gameplay frame' : null,
  } : null;
  return {
    layout,
    captions: captions?.enabled ? {
      font: captions.font_family || null,
      position: Number.isFinite(captions.anchor_y) ? Math.round(captions.anchor_y * 100) + '% down' : null,
      fill: captions.font_color || null,
      outline: captions.outline_ratio > 0 ? captions.outline_color : null,
    } : null,
    hook: template?.recipe?.hook?.enabled ? template.recipe.hook : null,
  };
}
