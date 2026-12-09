import assert from "node:assert/strict";
import test from "node:test";
import { completeRenderJob, getRenderJob, renderJobs, type RenderJob } from "./render-jobs.js";

function create(renderId: string, status: RenderJob["status"] = "queued") {
  const job = { renderId, jobId: "job", clipIndex: 0, status, progress: 0 };
  renderJobs.set(renderId, job);
  return job;
}

test("keeps active jobs and newest terminal statuses in completion order", () => {
  create("active-queue");
  create("active-render", "rendering");
  create("submitted-first");
  for (let i = 0; i < 257; i++) {
    const job = create(String(i), i % 2 === 0 ? "done" : "error");
    completeRenderJob(job);
  }
  const last = renderJobs.get("submitted-first")!;
  last.status = "done";
  last.outputUrl = "/videos/job/result.mp4";
  completeRenderJob(last);
  assert.equal(getRenderJob("0"), undefined);
  assert.equal(getRenderJob("1"), undefined);
  assert.equal(getRenderJob("2")?.status, "done");
  assert.equal(getRenderJob("3")?.status, "error");
  assert.equal(getRenderJob("submitted-first")?.outputUrl, "/videos/job/result.mp4");
  assert.equal(getRenderJob("active-queue")?.status, "queued");
  assert.equal(getRenderJob("active-render")?.status, "rendering");
  assert.equal(renderJobs.size, 258);
});

test("expires terminal jobs after 30 minutes without expiring active jobs", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: Date.now() });
  completeRenderJob(create("expiration", "error"));
  t.mock.timers.tick(30 * 60 * 1000 - 1);
  assert.equal(getRenderJob("expiration")?.status, "error");
  t.mock.timers.tick(1);
  assert.equal(getRenderJob("expiration"), undefined);
  assert.equal(getRenderJob("active-queue")?.status, "queued");
  assert.equal(getRenderJob("active-render")?.status, "rendering");
});
