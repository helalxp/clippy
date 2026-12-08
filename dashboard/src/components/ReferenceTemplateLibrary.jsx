import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, CheckCircle2, Clock3, FileVideo, Loader2, RefreshCw,
  Sparkles, Trash2, Upload, XCircle,
} from 'lucide-react';
import { apiFetch, apiJson } from '../lib/api';
import { getApiUrl } from '../config';
import TemplateStyleCard from './TemplateStyleCard';
import { applyLocalBoundary, buildSavedTemplateSummary } from '../lib/templateStyleSummary';
import { findingsToAccept } from '../lib/templateReview';

const VIDEO_ACCEPT = 'video/mp4,video/quicktime,video/webm,video/x-matroska,video/x-msvideo,.mp4,.mov,.mkv,.webm,.m4v,.avi';

const formatBytes = (value) => {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes <= 0) return '—';
  if (bytes >= 1024 ** 3) return (bytes / 1024 ** 3).toFixed(2) + ' GB';
  if (bytes >= 1024 ** 2) return (bytes / 1024 ** 2).toFixed(1) + ' MB';
  return Math.round(bytes / 1024) + ' KB';
};

const titleCase = (value) => String(value || 'unknown').replaceAll('_', ' ').replace(/\b\w/g, (char) => char.toUpperCase());

function templateRequestError(operation, error, fallback) {
  const message = String(error?.detail || error?.message || '');
  const networkFailure = error?.name === 'TypeError' && /failed to fetch|networkerror/i.test(message);
  const diagnosticId = message.match(/diagnostic ID:\s*([a-f0-9]+)/i)?.[1] || null;
  console.error('[Clippy Templates] Request failed', {
    operation,
    errorName: error?.name || 'Error',
    status: Number.isFinite(error?.status) ? error.status : null,
    networkFailure,
    diagnosticId,
  });
  if (networkFailure) {
    return `Could not reach Clippy's local backend while ${operation}. Check %LOCALAPPDATA%\\Clippy\\logs\\backend.log.`;
  }
  return error?.detail || error?.message || fallback;
}


const STATUS = {
  queued: { label: 'Queued', icon: Clock3, tone: 'text-muted' },
  running: { label: 'Analyzing', icon: Loader2, tone: 'text-brass' },
  completed: { label: 'Analysis complete', icon: CheckCircle2, tone: 'text-emerald-600' },
  partial: { label: 'Partial analysis', icon: AlertTriangle, tone: 'text-amber-600' },
  failed: { label: 'Analysis failed', icon: XCircle, tone: 'text-danger' },
  cancelled: { label: 'Cancelled', icon: XCircle, tone: 'text-muted' },
};

function mergeObject(target, patch) {
  Object.entries(patch || {}).forEach(([key, value]) => {
    if (value && typeof value === 'object' && !Array.isArray(value) &&
        target[key] && typeof target[key] === 'object' && !Array.isArray(target[key])) {
      mergeObject(target[key], value);
    } else {
      target[key] = value;
    }
  });
  return target;
}

function applyReviewCorrections(report, reviewByKey) {
  if (!report) return null;
  const result = JSON.parse(JSON.stringify(report));
  reviewByKey.forEach((review) => {
    if (review.decision !== 'accepted' || !review.correction) return;
    const patch = JSON.parse(JSON.stringify(review.correction));
    if (review.target_type === 'overview') {
      Object.assign(result, patch);
      return;
    }
    const collection = result[review.target_type];
    if (!Array.isArray(collection)) return;
    let finding = null;
    if (review.target_type === 'color_palette') {
      finding = collection[Number(review.target_id)];
    } else if (review.target_type === 'scenes') {
      finding = collection.find((item) => String(item.index) === String(review.target_id));
    } else {
      finding = collection.find((item) => item.id === review.target_id);
    }
    if (!finding) return;
    if (review.target_type === 'text_regions' && patch.typography?.font_family) {
      finding.human_font_family = patch.typography.font_family;
      delete patch.typography.font_family;
      if (!Object.keys(patch.typography).length) delete patch.typography;
    }
    mergeObject(finding, patch);
  });
  return result;
}

export default function ReferenceTemplateLibrary() {
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [file, setFile] = useState(null);
  const [name, setName] = useState('');
  const [category, setCategory] = useState('');
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [geminiConsent, setGeminiConsent] = useState(false);
  const [retryingAi, setRetryingAi] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState(null);
  const [selectedJobDetail, setSelectedJobDetail] = useState(null);
  const [reviewBusyKey, setReviewBusyKey] = useState('');
  const [savedTemplates, setSavedTemplates] = useState([]);
  const [deletingTemplateId, setDeletingTemplateId] = useState(null);
  const [savingDraft, setSavingDraft] = useState(false);
  const [draftSaveMessage, setDraftSaveMessage] = useState('');

  const loadJobDetail = useCallback(async (jobId) => {
    if (!jobId) {
      setSelectedJobDetail(null);
      return;
    }
    try {
      const data = await apiJson('/api/template-analysis/jobs/' + jobId);
      if (data.job?.id === jobId) setSelectedJobDetail(data.job);
    } catch (e) {
      setError(templateRequestError('loading the selected analysis report', e, 'Could not load the selected analysis report.'));
    }
  }, []);

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const data = await apiJson('/api/template-analysis/jobs');
      const nextJobs = data.jobs || [];
      setJobs(nextJobs);
      setSelectedJobId((current) => current && nextJobs.some((job) => job.id === current)
        ? current : (nextJobs[0]?.id || null));
      setError('');
    } catch (e) {
      setError(templateRequestError('loading reference analyses', e, 'Could not load reference analyses.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  const loadSavedTemplates = useCallback(async () => {
    try {
      const data = await apiJson('/api/template-library/templates');
      setSavedTemplates(data.templates || []);
    } catch (e) {
      setError(templateRequestError('loading the local template library', e, 'Could not load saved template drafts.'));
    }
  }, []);

  useEffect(() => { load(); loadSavedTemplates(); }, [load, loadSavedTemplates]);
  useEffect(() => { loadJobDetail(selectedJobId); }, [selectedJobId, loadJobDetail]);

  const hasActiveJobs = useMemo(
    () => jobs.some((job) => ['queued', 'running'].includes(job.status)),
    [jobs],
  );

  useEffect(() => {
    if (!hasActiveJobs) return undefined;
    const timer = window.setInterval(() => {
      load(true);
      if (selectedJobId) loadJobDetail(selectedJobId);
    }, 1800);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs, load, loadJobDetail, selectedJobId]);

  const selectedJobSummary = jobs.find((job) => job.id === selectedJobId) || null;
  const selectedJob = selectedJobSummary
    ? { ...selectedJobSummary, ...(selectedJobDetail?.id === selectedJobId ? selectedJobDetail : {}) }
    : null;
  const report = selectedJob?.report || null;
  const aiStatus = selectedJob?.ai_status || report?.ai_status || 'pending';
  const deterministic = report?.deterministic || null;
  const rawVisual = report?.ai_report || null;
  const samples = deterministic?.samples || [];
  const reviewByKey = useMemo(
    () => new Map((selectedJob?.review?.items || []).map((item) => [item.target_type + ':' + item.target_id, item])),
    [selectedJob?.review],
  );
  const visual = useMemo(
    () => {
      const withBoundary = applyLocalBoundary(rawVisual, deterministic?.horizontal_boundary);
      const withLocalFonts = withBoundary ? {...withBoundary, text_regions: (withBoundary.text_regions || []).map(region => ({
        ...region, local_font_family: report?.local_font_matches?.[region.id],
      }))} : withBoundary;
      return applyReviewCorrections(withLocalFonts, reviewByKey);
    },
    [rawVisual, deterministic?.horizontal_boundary, report?.local_font_matches, reviewByKey],
  );
  const sampleById = useMemo(
    () => new Map(samples.map((sample) => [sample.asset_id, sample])),
    [samples],
  );
  const submit = async (event) => {
    event.preventDefault();
    if (!file || submitting || !rightsConfirmed) return;
    setSubmitting(true);
    setError('');
    try {
      const body = new FormData();
      body.append('video', file);
      body.append('name', name.trim());
      body.append('category', category.trim());
      body.append('rights_confirmed', 'true');
      body.append('gemini_consent', geminiConsent ? 'true' : 'false');
      const headers = {};
      if (geminiConsent) {
        // The Gemini key is intentionally browser-local. Send it only on this
        // explicitly consented request; never persist it in the analysis job.
        const geminiKey = localStorage.getItem('gemini_key') || '';
        if (!geminiKey.trim()) {
          throw new Error('Gemini visual analysis is enabled, but no Gemini API key is saved in Settings.');
        }
        headers['X-Gemini-Key'] = geminiKey.trim();
      }
      const response = await apiFetch('/api/template-analysis/jobs', {
        method: 'POST',
        headers,
        body,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || 'Could not start reference analysis.');
      const job = payload.job;
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      setSelectedJobId(job.id);
      setFile(null);
      setName('');
      setCategory('');
      setRightsConfirmed(false);
      const input = document.getElementById('template-reference-upload');
      if (input) input.value = '';
    } catch (e) {
      setError(templateRequestError('uploading the reference video', e, 'Could not start reference analysis.'));
    } finally {
      setSubmitting(false);
    }
  };

  const chooseCatalogLayout = async (layout) => {
    if (!selectedJobId || reviewBusyKey) return;
    const jobId = selectedJobId;
    setReviewBusyKey('catalog-layout');
    setError('');
    try {
      const response = await apiJson('/api/template-analysis/jobs/' + jobId + '/catalog-layout', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({layout}),
      });
      setSelectedJobDetail((detail) => detail?.id === jobId ? { ...detail, review: response.review } : detail);
      await loadJobDetail(jobId);
      return true;
    } catch (e) {
      setError(templateRequestError('saving the catalog layout', e, 'Could not save layout.'));
      return false;
    } finally {
      setReviewBusyKey('');
    }
  };

  const retryAi = async () => {
    if (!selectedJobId || retryingAi) return;
    const jobId = selectedJobId;
    setRetryingAi(true);
    setError('');
    try {
      const geminiKey = (localStorage.getItem('gemini_key') || '').trim();
      const { job } = await apiJson('/api/template-analysis/jobs/' + jobId + '/retry-ai', {
        method: 'POST',
        headers: geminiKey ? { 'X-Gemini-Key': geminiKey } : {},
      });
      setJobs((items) => items.map((item) => item.id === jobId ? { ...item, ...job } : item));
      setSelectedJobDetail((detail) => detail?.id === jobId ? job : detail);
    } catch (e) {
      setError(templateRequestError('retrying the AI analysis', e, 'Could not retry AI analysis.'));
    } finally {
      setRetryingAi(false);
    }
  };

  const remove = async (jobId) => {
    if (!window.confirm('Delete this reference analysis and its uploaded source video? This cannot be undone.')) return;
    try {
      await apiJson('/api/template-analysis/jobs/' + jobId, { method: 'DELETE' });
      setJobs((current) => current.filter((item) => item.id !== jobId));
      setSelectedJobDetail((current) => current?.id === jobId ? null : current);
      setSelectedJobId((current) => current === jobId ? null : current);
      setError('');
    } catch (e) {
      setError(e?.detail || e?.message || 'Could not delete reference analysis.');
    }
  };

  const saveDraftTemplate = async () => {
    if (!selectedJob || savingDraft || deletingTemplateId || (!rawVisual && !selectedJob.review?.layout)) return;
    setSavingDraft(true);
    setDraftSaveMessage('');
    try {
      for (const finding of findingsToAccept(rawVisual, selectedJob.review)) {
        const result = await apiJson('/api/template-analysis/jobs/' + selectedJob.id + '/review', {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(finding),
        });
        setSelectedJobDetail((current) => current?.id === selectedJob.id ? { ...current, review: result.review } : current);
      }
      const response = await apiJson('/api/template-analysis/jobs/' + selectedJob.id + '/draft-template', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: selectedJob.name || (selectedJob.original_filename || 'Reference template').replace(/\\.[^.]+$/, ''),
          description: 'Draft created from a reviewed reference-video analysis.',
          category: selectedJob.category || 'Uncategorized',
          tags: [],
        }),
      });
      const template = response.template;
      setSavedTemplates((current) => [template, ...current.filter((item) => item.id !== template.id)]);
      window.dispatchEvent(new Event('clippy:templates-changed'));
      setDraftSaveMessage('Saved "' + template.name + '" as a local template draft.');
    } catch (e) {
      setError(e?.detail || e?.message || 'Could not save the reviewed template draft.');
    } finally {
      setSavingDraft(false);
    }
  };

  const deleteSavedTemplate = async (template) => {
    if (deletingTemplateId || savingDraft || !window.confirm(
      'Delete "' + template.name + '" from the template library? Your source video, analysis and exported clips will stay.'
    )) return;
    setDeletingTemplateId(template.id);
    setError('');
    setDraftSaveMessage('');
    try {
      await apiJson('/api/template-library/templates/' + encodeURIComponent(template.id)
        + '?revision=' + encodeURIComponent(template.revision), { method: 'DELETE' });
      setSavedTemplates((current) => current.filter((item) => item.id !== template.id));
      window.dispatchEvent(new Event('clippy:templates-changed'));
      setDraftSaveMessage('Deleted "' + template.name + '" from the template library.');
    } catch (e) {
      if (e?.status === 404 || e?.status === 409) await loadSavedTemplates();
      setError(templateRequestError('deleting the local template', e, 'Could not delete this template.'));
    } finally {
      setDeletingTemplateId(null);
    }
  };

  const cancel = async (jobId) => {
    try {
      const data = await apiJson('/api/template-analysis/jobs/' + jobId + '/cancel', { method: 'POST' });
      setJobs((current) => current.map((item) => item.id === jobId ? data.job : item));
      setSelectedJobDetail((current) => current?.id === jobId ? { ...current, ...data.job } : current);
    } catch (e) {
      setError(e?.detail || e?.message || 'Could not cancel analysis.');
    }
  };

  return (
    <div className="max-w-7xl mx-auto">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4 mb-8">
        <div>
          <p className="eyebrow text-brass mb-2">WORKSPACE · REFERENCE ANALYSIS</p>
          <h1 className="font-display text-3xl text-ink">Templates</h1>
          <p className="text-muted mt-2 max-w-3xl">
            Upload an already-edited video to identify its layout and speech caption style.
            Review the reference and save it as a template to use during clip generation.
          </p>
        </div>
        <button onClick={() => { load(); loadSavedTemplates(); if (selectedJobId) loadJobDetail(selectedJobId); }} disabled={loading} className="btn-ghost px-4 py-2 text-sm shrink-0">
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} /> Refresh
        </button>
      </div>

      <form onSubmit={submit} className="card p-5 sm:p-6 mb-6">
        <div className="flex items-center gap-3 mb-5">
          <div className="w-10 h-10 rounded-input bg-brass/15 flex items-center justify-center">
            <Upload size={18} className="text-brass" />
          </div>
          <div>
            <h2 className="text-base font-medium text-ink">Analyze a finished reference video</h2>
            <p className="text-xs text-muted mt-0.5">Creates a durable analysis job. You can leave the page while it runs.</p>
          </div>
        </div>

        <div className="grid md:grid-cols-[1.4fr_1fr_1fr] gap-3">
          <label className="block">
            <span className="eyebrow mb-1.5 block">Reference video</span>
            <input id="template-reference-upload" type="file" accept={VIDEO_ACCEPT}
              onChange={(event) => setFile(event.target.files?.[0] || null)}
              className="input-field !py-2.5" required />
            {file && <span className="readout mt-1.5 block">{file.name} · {formatBytes(file.size)}</span>}
          </label>
          <label className="block">
            <span className="eyebrow mb-1.5 block">Template name (optional)</span>
            <input value={name} onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Fast podcast captions" className="input-field !py-2.5" maxLength={120} />
          </label>
          <label className="block">
            <span className="eyebrow mb-1.5 block">Category (optional)</span>
            <input value={category} onChange={(event) => setCategory(event.target.value)}
              placeholder="Podcast, education, gaming…" className="input-field !py-2.5" maxLength={80} />
          </label>
        </div>

        <div className="mt-4 grid gap-3">
          <label className="flex items-start gap-3 text-sm text-ink2">
            <input type="checkbox" checked={rightsConfirmed}
              onChange={(event) => setRightsConfirmed(event.target.checked)} className="mt-1 accent-brass" />
            <span>I own this reference video or have permission to analyze it as an editing reference.</span>
          </label>
          <label className="flex items-start gap-3 text-sm text-ink2">
            <input type="checkbox" checked={geminiConsent}
              onChange={(event) => setGeminiConsent(event.target.checked)} className="mt-1 accent-brass" />
            <span>
              <span className="font-medium">Enable Gemini visual analysis.</span>
              <span className="block text-xs text-muted mt-0.5">
                Clippy sends bounded, resized sample frames and timestamps to Google, not the full source video.
                Without this consent, Clippy only analyzes the video locally.
              </span>
            </span>
          </label>
        </div>

        <div className="mt-5 flex flex-col sm:flex-row sm:items-center gap-3">
          <button type="submit" disabled={!file || !rightsConfirmed || submitting}
            className="btn-primary px-5 py-2.5 text-sm disabled:opacity-50">
            {submitting ? <><Loader2 size={15} className="animate-spin" /> Uploading reference</> : <><Sparkles size={15} /> Start analysis</>}
          </button>
          <span className="text-xs text-muted">Fonts are ranked visual candidates, not verified original font-file identification.</span>
        </div>
      </form>

      {error && <div className="mb-6 rounded-input border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger">{error}</div>}
      {draftSaveMessage && <div className="mb-6 rounded-input border border-emerald-600/30 bg-emerald-500/5 px-4 py-3 text-sm text-emerald-800">{draftSaveMessage}</div>}

      {savedTemplates.length > 0 && (
        <section className="card p-4 mb-5">
          <div className="flex items-center justify-between gap-3 mb-3">
            <h2 className="text-sm font-semibold text-ink">Saved local template drafts</h2>
            <span className="readout">{savedTemplates.length} templates</span>
          </div>
          <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-2">
            {savedTemplates.map((template) => {
              const saved = buildSavedTemplateSummary(template);
              return (
                <div key={template.id} className="rounded-input border border-rule p-3 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium text-ink truncate">{template.name}</p>
                    <button type="button" className="btn-ghost shrink-0 px-2 py-1 text-xs text-danger"
                      disabled={Boolean(deletingTemplateId) || savingDraft}
                      aria-label={'Delete template ' + template.name} onClick={() => deleteSavedTemplate(template)}>
                      {deletingTemplateId === template.id ? 'Deleting...' : 'Delete'}
                    </button>
                  </div>
                  <p className="readout mt-1 truncate">{template.category} · revision {template.revision}</p>
                  <p className="text-[11px] text-muted mt-2">Local draft · {new Date(template.updated_at).toLocaleDateString()}</p>
                  <dl className="mt-3 space-y-2 text-xs text-muted">
                    <div><dt className="font-medium text-ink">Layout</dt>
                      <dd>{[saved.layout?.label, saved.layout?.split, saved.layout?.fit].filter(Boolean).join(' · ') || 'No saved layout preset'}</dd>
                    </div>
                    <div><dt className="font-medium text-ink">Speech captions</dt>
                      <dd>{saved.captions ? [saved.captions.position, saved.captions.font && ('Font setting: ' + saved.captions.font),
                        saved.captions.fill && ('Text ' + saved.captions.fill), saved.captions.outline && ('Outline ' + saved.captions.outline)]
                        .filter(Boolean).join(' · ') : 'Not saved'}</dd>
                    </div>
                  </dl>
                </div>
              );
            })}
          </div>
        </section>
      )}

      <div className="grid xl:grid-cols-[340px_minmax(0,1fr)] gap-5 items-start">
        <aside className="card p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-ink">Reference analyses</h2>
            <span className="readout">{jobs.length} jobs</span>
          </div>
          {loading && !jobs.length && <div className="py-10 flex justify-center"><Loader2 className="animate-spin text-brass" /></div>}
          {!loading && !jobs.length && (
            <div className="py-10 text-center">
              <FileVideo size={28} className="mx-auto text-brass mb-3" />
              <p className="text-sm text-ink font-medium">No reference analyses yet</p>
              <p className="text-xs text-muted mt-1">Upload a finished clip to create your first report.</p>
            </div>
          )}
          <div className="space-y-2">
            {jobs.map((job) => {
              const status = STATUS[job.status] || STATUS.queued;
              const Icon = status.icon;
              const active = ['queued', 'running'].includes(job.status);
              return (
                <button key={job.id} type="button" onClick={() => setSelectedJobId(job.id)}
                  className={'w-full text-left rounded-input border p-3 transition-colors ' + (selectedJobId === job.id ? 'border-brass bg-brass/5' : 'border-rule hover:bg-paper2')}>
                  <span className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-ink truncate">{job.name || job.original_filename}</span>
                    <Icon size={14} className={status.tone + ' shrink-0 ' + (job.status === 'running' ? 'animate-spin' : '')} />
                  </span>
                  <span className="readout mt-1 block truncate">{job.category} · {formatBytes(job.source_size_bytes)}</span>
                  <span className={'text-[11px] mt-2 block ' + status.tone}>{status.label}{active ? ' · ' + (job.progress || 0) + '%' : ''}</span>
                  {active && <span className="block h-1 rounded-full bg-paper2 mt-2 overflow-hidden"><span className="block h-full bg-brass" style={{ width: Math.max(0, Math.min(100, job.progress || 0)) + '%' }} /></span>}
                </button>
              );
            })}
          </div>
        </aside>

        <section className="min-w-0 space-y-5">
          {!selectedJob && <div className="card p-10 text-center text-sm text-muted">Choose an analysis job to inspect its report.</div>}
          {selectedJob && (
            <>
              <div className="card p-5">
                <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
                  <div className="min-w-0">
                    <p className="eyebrow text-brass">ANALYSIS JOB</p>
                    <h2 className="text-xl font-semibold text-ink mt-1 break-words">{selectedJob.name || selectedJob.original_filename}</h2>
                    <p className="readout mt-1">{selectedJob.original_filename} · {formatBytes(selectedJob.source_size_bytes)}</p>
                    <video
                      className="mt-4 w-full max-h-[520px] rounded-input bg-black"
                      controls
                      playsInline
                      preload="metadata"
                      src={getApiUrl('/api/template-analysis/jobs/' + selectedJob.id + '/source')}
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={'text-xs font-medium ' + ((STATUS[selectedJob.status] || STATUS.queued).tone)}>
                      {(STATUS[selectedJob.status] || STATUS.queued).label}
                    </span>
                    {((visual || selectedJob.review?.layout) && ['completed', 'partial'].includes(selectedJob.status)) && (
                      <button
                        onClick={saveDraftTemplate}
                        disabled={savingDraft || Boolean(reviewBusyKey) || Boolean(deletingTemplateId)}
                        title="Accept unreviewed findings and save them as a reusable local template"
                        className="btn-primary px-3 py-1.5 text-xs disabled:opacity-50"
                      >
                        {savingDraft ? <><Loader2 size={13} className="animate-spin" /> Saving</> : 'Save template'}
                      </button>
                    )}
                    {['queued', 'running'].includes(selectedJob.status) && (
                      <button onClick={() => cancel(selectedJob.id)} className="btn-ghost px-3 py-1.5 text-xs">Cancel</button>
                    )}
                    {!['queued', 'running'].includes(selectedJob.status) && (
                      <button onClick={() => remove(selectedJob.id)} className="btn-ghost px-3 py-1.5 text-xs text-danger">
                        <Trash2 size={13} /> Delete
                      </button>
                    )}
                  </div>
                </div>
                {['queued', 'running'].includes(selectedJob.status) && (
                  <div className="mt-4">
                    <div className="flex justify-between readout"><span>{titleCase(selectedJob.stage)}</span><span>{selectedJob.progress || 0}%</span></div>
                    <div className="h-1.5 bg-paper2 rounded-full overflow-hidden mt-2"><div className="h-full bg-brass transition-all" style={{ width: Math.max(1, Math.min(100, selectedJob.progress || 1)) + '%' }} /></div>
                  </div>
                )}
                {selectedJob.error && <p className="mt-3 text-sm text-danger">{selectedJob.error}</p>}
                {visual && <p className="mt-3 text-xs text-muted">Saving accepts available unreviewed findings. Your corrections and rejected findings are preserved.{aiStatus === 'partial' ? ' AI analysis remains partial.' : ''}</p>}
                {!visual && selectedJob.review?.layout && <p className="mt-3 text-xs text-muted">The saved template will contain your chosen layout; AI-derived styles are unavailable.</p>}
                {selectedJob.gemini_consent && deterministic?.samples?.length > 0 &&
                  ['partial','cancelled'].includes(selectedJob.status) &&
                  ['partial','failed','cancelled'].includes(aiStatus) && (
                  <div className="mt-3">
                    <button type="button" className="btn-primary px-3 py-1.5 text-xs"
                      disabled={retryingAi} onClick={retryAi}>{retryingAi ? 'Queuing…' : 'Retry AI only'}</button>
                    <p className="mt-1 text-xs text-muted">Uses your saved frames. Completed AI sections are kept.</p>
                  </div>
                )}
              </div>

              {report && <TemplateStyleCard key={selectedJob.id} jobId={selectedJob.id} visual={visual} reviewByKey={reviewByKey}
                sampleById={sampleById} boundary={deterministic?.horizontal_boundary}
                reviewBusyKey={reviewBusyKey} aiStatus={aiStatus} aiError={report.ai_error}
                catalogLayout={selectedJob.review?.layout} suggestedLayout={selectedJob.suggested_layout}
                canChangeLayout={['completed', 'partial'].includes(selectedJob.status) && !savingDraft}
                chooseCatalogLayout={chooseCatalogLayout} />}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
