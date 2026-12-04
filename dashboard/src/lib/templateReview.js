// Saving explicitly accepts unreviewed findings while preserving prior decisions.
export function findingsToAccept(report, review) {
  if (!report) return [];
  const decided = new Set((review?.items || []).map(item => `${item.target_type}:${item.target_id}`));
  const pending = [];
  const add = (type, id) => {
    const target_id = String(id);
    if (!decided.has(`${type}:${target_id}`)) pending.push({ target_type: type, target_id, decision: 'accepted', note: '' });
  };
  if (report.overview_evidence?.length) add('overview', 'overview');
  for (const type of ['color_palette', 'backgrounds', 'compositions', 'text_regions', 'graphic_overlays', 'effects', 'transitions', 'scenes']) {
    (report[type] || []).forEach((item, index) => {
      if (type === 'compositions' && review?.preferred_composition_id && item.id !== review.preferred_composition_id) return;
      add(type, type === 'color_palette' ? index : type === 'scenes' ? item.index : item.id);
    });
  }
  return pending;
}
