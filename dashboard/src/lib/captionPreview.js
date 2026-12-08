// Template generation saves the hook-only file beneath the captioned file.
export function captionPreviewFile(serverFile, hasTemplate, hasLocalHook) {
    if (!hasTemplate || hasLocalHook || !serverFile) return null;
    const hookFile = serverFile.replace(/^subtitled_\d+_/, '');
    return /^hooked_\d+_/.test(hookFile) ? hookFile : null;
}
