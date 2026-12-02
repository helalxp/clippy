export function recoveryNeeded(project) {
  return Boolean(project?.archive_pending || project?.status === 'archive_failed'
    || (project?.source_video?.retention_requested && !project.source_video.retained));
}

export function recoveryMessage(project) {
  if (!project || project.deleted || project.archive_pending || project.status !== 'completed') {
    return { ok: false, text: 'Recovery is not complete. Your working files are still protected.' };
  }
  if (project.source_video?.retention_requested && !project.source_video.retained) {
    return { ok: false, text: 'Clips were saved, but the requested source is still missing. Your working files are protected.' };
  }
  return { ok: true, text: 'Project saved to the Library.' };
}
