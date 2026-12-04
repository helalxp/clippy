import React, { useState } from 'react';
import { getApiUrl } from '../config';
import { boxesForSplit, buildStyleSummary, getStackedSplit } from '../lib/templateStyleSummary';

function SplitEditor({ jobId, layout, percent, sampleById, busy, review, onSave }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(percent);
  const sample = sampleById.get(layout.measured_boundary?.evidence_asset_id) || (layout.evidence || []).map(e=>sampleById.get(e.asset_id)).find(Boolean);
  const corrected = Boolean(review?.decision === 'accepted' && review?.correction?.subject_regions);
  return <div className="mt-2">
    <p className="text-sm text-ink">{percent}% top / {100-percent}% bottom <span className="text-xs text-muted">({corrected ? 'saved correction' : layout.measured_boundary ? 'measured from frames' : 'AI estimate'})</span></p>
    <button type="button" className="btn-ghost mt-2 px-3 py-1 text-xs" aria-expanded={open}
      onClick={()=>{setDraft(percent);setOpen(!open);}}>{open ? 'Close split editor' : 'Adjust split'}</button>
    {open && <div className="mt-3 space-y-3">
      {sample && <div className="relative w-full max-w-[210px] overflow-hidden rounded-input bg-black">
        <img className="block h-auto w-full" src={getApiUrl('/api/template-analysis/jobs/'+jobId+'/evidence/'+sample.asset_id)} alt="Reference frame with the split guide" />
        <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 h-0.5 bg-amber-400" style={{top:draft+'%'}} />
      </div>}
      <label className="block text-xs text-ink">Split position: {draft}% top / {100-draft}% bottom
        <input aria-label="Top panel height" className="mt-2 block w-full max-w-[230px] accent-amber-400" type="range" min="5" max="95" step="1" value={draft}
          onChange={e=>setDraft(Number(e.target.value))} />
      </label>
      <button type="button" className="btn-primary px-3 py-1.5 text-xs" disabled={busy} onClick={async()=>{
        if (await onSave('compositions',layout.id,'accepted',review?.note || '',{...review?.correction,subject_regions:boxesForSplit(draft)})) setOpen(false);
      }}>{busy ? 'Saving…' : 'Save split'}</button>
      <p className="text-xs text-muted">Saves to this analysis without another AI call. Export layout is not part of this screen preview.</p>
    </div>}
  </div>;
}

export default function TemplateStyleCard({ jobId, visual, reviewByKey, sampleById, reviewBusyKey, updateReview, aiStatus, aiError, preferredLayoutId, chooseLayout }) {
  const style=buildStyleSummary(visual,reviewByKey,preferredLayoutId);
  const split=getStackedSplit(style.layout);
  const label=style.layout?.kind?.replaceAll('_',' ');
  const captions=style.captions;
  return <div className="card p-5">
    <h3 className="text-lg font-semibold text-ink">Template style</h3>
    {!visual ? <p className="mt-2 text-sm text-muted">{aiError || (aiStatus==='not_consented' ? 'AI analysis was not enabled for this reference.' : 'An AI style summary is not available yet.')}</p> : <>
      {aiStatus==='partial' && <p className="mt-2 rounded-input bg-amber-500/10 p-3 text-sm text-ink">Partial analysis. {aiError}</p>}
      <dl className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="rounded-input border border-rule p-3"><dt className="font-semibold text-ink">Layout</dt>
          <dd className="mt-1 text-sm text-muted">{(style.layout?.measured_boundary && /\d+\s*%|\b(?:top|bottom) half\b|\b\d{2}\s*[/:]\s*\d{2}\b/.test(style.layout?.description || '') ? 'Stacked layout' : style.layout?.description) || label || (style.multipleLayouts ? 'Layout changes during the video' : 'Not confirmed')}</dd>
          {style.multipleLayouts && <div className="mt-3 space-y-2">
            <p className="text-xs text-muted">This video uses more than one layout. Choose which one to keep.</p>
            {style.layouts.map((option) => <button type="button" key={option.id}
              disabled={Boolean(reviewBusyKey) || ['pending','running'].includes(aiStatus)}
              onClick={() => chooseLayout(option.id)} aria-pressed={option.id===preferredLayoutId}
              className="btn-ghost block px-2 py-1 text-left text-xs">
              {option.id===preferredLayoutId ? 'Selected: ' : 'Choose: '}{option.description || option.kind.replaceAll('_',' ')}
            </button>)}
          </div>}
          {split!==null && <SplitEditor key={jobId+'-'+style.layout.id+'-'+split} jobId={jobId} layout={style.layout} percent={split} sampleById={sampleById}
            busy={reviewBusyKey==='compositions:'+style.layout.id} review={reviewByKey.get('compositions:'+style.layout.id)} onSave={updateReview} />}
        </div>
        <div className="rounded-input border border-rule p-3"><dt className="font-semibold text-ink">Captions</dt>
          <dd className="mt-1 text-sm text-muted">{captions?.style.length ? captions.style.join(' · ') : 'Style not confirmed'}
            {captions?.position!=null && <span className="mt-1 block">About {captions.position}% down the frame</span>}
            {captions?.accents?.length > 0 && <span className="mt-1 block">Accent colors: {captions.accents.join(', ')}</span>}
            {captions?.font && <span className="mt-1 block">{captions.font}{captions.fontConfirmed ? ' (reviewed)' : '-like (estimate)'}</span>}
          </dd>
        </div>
        <div className="rounded-input border border-rule p-3"><dt className="font-semibold text-ink">Opening hook</dt><dd className="mt-1 text-sm text-muted">{style.hook}</dd></div>
        <div className="rounded-input border border-rule p-3"><dt className="font-semibold text-ink">Cuts</dt><dd className="mt-1 text-sm text-muted">{style.cuts}</dd></div>
      </dl>
    </>}
  </div>;
}
