// Only settings used by the renderer are auto-accepted for new drafts.
export function findingsToAccept(report, review) {
  if (!report) return [];
  const decided = new Set((review?.items || []).map(item => item.target_type + ':' + item.target_id));
  const pending = [];
  const add = (type, id) => {
    if (typeof id === 'string' && id && !decided.has(type + ':' + id)) {
      pending.push({target_type:type, target_id:id, decision:'accepted', note:''});
    }
  };
  for (const item of report.compositions || []) {
    if (!review?.preferred_composition_id || item.id === review.preferred_composition_id) add('compositions', item.id);
  }
  for (const item of report.text_regions || []) {
    if (item.role === 'caption' || (item.role === 'hook' && item.confidence === 'high')) add('text_regions', item.id);
  }
  return pending;
}
