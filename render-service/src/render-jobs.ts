// --- Render status types ---

export type RenderStatus = "queued" | "rendering" | "done" | "error";

export interface RenderJob {
  renderId: string;
  jobId: string;
  clipIndex: number;
  status: RenderStatus;
  progress: number;
  outputUrl?: string;
  error?: string;
}

export const renderJobs = new Map<string, RenderJob>();

// Cache statuses only; the outputs are managed separately by the application.
const terminalJobs = new Map<string, number>();
const terminalLimit = 256;
const terminalTtlMs = 30 * 60 * 1000;

function pruneTerminalJobs(now: number) {
  for (const [renderId, finishedAt] of terminalJobs) {
    if (terminalJobs.size <= terminalLimit && now - finishedAt < terminalTtlMs) break;
    terminalJobs.delete(renderId);
    renderJobs.delete(renderId);
  }
}

export function completeRenderJob(job: RenderJob) {
  if ((job.status !== "done" && job.status !== "error") ||
      renderJobs.get(job.renderId) !== job) return;
  const now = Date.now();
  if (!terminalJobs.has(job.renderId)) terminalJobs.set(job.renderId, now);
  pruneTerminalJobs(now);
}

export function getRenderJob(renderId: string): RenderJob | undefined {
  pruneTerminalJobs(Date.now());
  return renderJobs.get(renderId);
}
