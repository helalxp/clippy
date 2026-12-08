import React, { useState } from 'react';
import { getApiUrl } from '../config';
import { buildSavedTemplateSummary, buildStyleSummary, catalogChoice, layoutPresetOptions } from '../lib/templateStyleSummary';

function SplitEditor({ jobId, layout, savedSplit, sample, busy, onSave }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(layout.top_percent);
  const above = layout.kind === 'camera_above_content';
  return <div className="mt-3">
    <button type="button" className="btn-ghost px-3 py-1 text-xs" aria-expanded={open}
      onClick={() => { setDraft(layout.top_percent); setOpen(!open); }}>{open ? 'Close split editor' : 'Adjust split'}</button>
    {open && <div className="mt-3 space-y-3">
      {sample && <div className="relative w-full max-w-[210px] overflow-hidden rounded-input bg-black">
        <img className="block h-auto w-full" src={getApiUrl('/api/template-analysis/jobs/' + jobId + '/evidence/' + sample.asset_id)} alt="Reference frame with split guide" />
        <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 h-0.5 bg-amber-400" style={{top:draft + '%'}} />
      </div>}
      <label className="block text-xs text-ink">Split position: {draft}% top / {100 - draft}% bottom
        <input aria-label="Top panel height" className="mt-2 block w-full max-w-[230px] accent-amber-400" type="range"
          min={above ? 10 : 25} max={above ? 75 : 90} step="1" value={draft} disabled={busy}
          onChange={e => setDraft(Number(e.target.value))} />
      </label>
      <button type="button" className="btn-primary px-3 py-1.5 text-xs" disabled={busy || draft === savedSplit}
        onClick={async () => { if (await onSave({...layout, top_percent:draft})) setOpen(false); }}>Save split</button>
    </div>}
  </div>;
}

export default function TemplateStyleCard({ jobId, visual, reviewByKey, sampleById, boundary, reviewBusyKey, aiStatus, aiError, catalogLayout, suggestedLayout, canChangeLayout, chooseCatalogLayout }) {
  const [showPresets, setShowPresets] = useState(false);
  const active = catalogLayout || suggestedLayout;
  const busy = Boolean(reviewBusyKey);
  const selectLayout = async (choice) => {
    if (await chooseCatalogLayout(choice)) setShowPresets(false);
  };
  const layout = buildSavedTemplateSummary({saved_layout:active}).layout;
  const captions = buildStyleSummary(visual, reviewByKey).captions;
  const editableSplit = canChangeLayout && ['camera_above_content','camera_below_content'].includes(active?.kind)
    ? catalogChoice(active.kind, active, boundary?.top_percent) : null;
  const sample = sampleById.get(boundary?.evidence_asset_id)
    || visual?.compositions?.flatMap(item => item.evidence || []).map(item => sampleById.get(item.asset_id)).find(Boolean)
    || [...sampleById.values()][Math.floor(sampleById.size / 2)];
  return <div className="card p-5 space-y-4">
    {(aiStatus === 'partial' || aiStatus === 'failed') && aiError &&
      <p className="rounded-input bg-amber-500/10 p-3 text-sm text-ink">{aiError}</p>}
    <section aria-label="Layout">
      <h3 className="font-semibold text-ink">Layout</h3>
      <p className="mt-1 text-sm text-muted">{layout ? [layout.label, layout.split].filter(Boolean).join(' / ') : 'Layout not confirmed'}</p>
      {layout && catalogLayout && <p className="mt-1 text-xs text-muted">Edited by you</p>}
      {canChangeLayout && <div className="mt-2 space-y-2">
        <button type="button" className="btn-ghost px-3 py-1 text-xs" disabled={busy}
          aria-expanded={showPresets} onClick={() => setShowPresets(!showPresets)}>
          {showPresets ? 'Close layout presets' : layout ? 'Change layout' : 'Choose layout'}
        </button>
        {showPresets && <div className="flex flex-wrap gap-2">
          {layoutPresetOptions.map(([kind, label]) => <button key={kind} type="button"
            className="btn-ghost px-3 py-1.5 text-xs" disabled={busy || kind === active?.kind}
            onClick={() => selectLayout(catalogChoice(kind, active, boundary?.top_percent))}>{label}</button>)}
          {catalogLayout && <button type="button" className="btn-ghost px-3 py-1.5 text-xs" disabled={busy}
            onClick={() => selectLayout(null)}>{suggestedLayout ? 'Use automatic layout' : 'Clear manual layout'}</button>}
        </div>}
      </div>}
      {editableSplit && <SplitEditor key={jobId + '-' + editableSplit.kind + '-' + editableSplit.top_percent} jobId={jobId}
        layout={editableSplit} savedSplit={active.top_percent} sample={sample} busy={busy} onSave={chooseCatalogLayout} />}
    </section>
    <section aria-label="Speech captions">
      <h3 className="font-semibold text-ink">Speech captions</h3>
      {captions ? <p className="mt-1 text-sm text-muted">
        {captions.position != null && <span className="block">About {captions.position}% down the screen</span>}
        {captions.font && <span className="block">{captions.font}{captions.fontConfirmed ? ' (reviewed)' : ' (estimate)'}</span>}
        {captions.style.length > 0 && <span className="block">{captions.style.join(' / ')}</span>}
      </p> : <p className="mt-1 text-sm text-muted">Caption style not confirmed</p>}
    </section>
  </div>;
}
