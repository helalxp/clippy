// Configuration for API endpoints
// If VITE_API_URL is set (e.g. in production), use it.
// Otherwise, default to empty string which means relative paths (proxied in dev).

export const API_BASE_URL = import.meta.env?.VITE_API_URL || '';

const isJobSource = (path) => /^\/api\/source\/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(path);

export const getProcessingPreviewMedia = (media, jobId, isDesktop, isComplete) => {
    if (!isDesktop || media?.type !== 'url') return media;
    // The desktop CSP disallows remote frames. Link jobs already retain a local MP4.
    const path = '/api/source/' + jobId;
    return isComplete && isJobSource(path) ? { type: 'server', payload: path } : { type: 'pending' };
};

export const getApiUrl = (path) => {
    const runtimeBase = typeof window !== 'undefined' && window.__CLIPPY_API_BASE_URL__
        ? window.__CLIPPY_API_BASE_URL__
        : API_BASE_URL;
    const sessionToken = typeof window !== 'undefined' ? window.__CLIPPY_API_TOKEN__ : '';
    if (path.startsWith('http')) {
        // Some APIs return absolute media URLs. Add the token only when the URL
        // points back to this Clippy instance; never rewrite third-party URLs.
        if (sessionToken) {
            try {
                const absoluteUrl = new URL(path);
                const apiOrigin = new URL(runtimeBase, window.location.href).origin;
                const isMedia = /^\/(videos|thumbnails|reference-templates-media)(\/|$)/.test(absoluteUrl.pathname);
                const isTemplateEvidence = /^\/api\/template-analysis\/jobs\/tjob_[a-f0-9]{32}\/evidence\/reference_frame_[0-9]{3}$/i.test(absoluteUrl.pathname);
                const isTemplateSource = /^\/api\/template-analysis\/jobs\/tjob_[a-f0-9]{32}\/source$/i.test(absoluteUrl.pathname);
                if (absoluteUrl.origin === apiOrigin && (isMedia || isTemplateEvidence || isTemplateSource || isJobSource(absoluteUrl.pathname))) {
                    absoluteUrl.searchParams.set('token', sessionToken);
                    return absoluteUrl.toString();
                }
            } catch (_) { /* preserve malformed or non-browser URLs unchanged */ }
        }
        return path;
    }
    // Ensure path starts with / if not present
    const normalizedPath = path.startsWith('/') ? path : `/${path}`;
    const url = `${runtimeBase}${normalizedPath}`;
    // Browser media elements cannot attach X-Clippy-Token headers. Scope only
    // local static-media URLs with the current desktop session token instead.
    const mediaPath = normalizedPath.split('?')[0];
    const isStaticMedia = /^\/(videos|thumbnails|reference-templates-media)(\/|$)/.test(mediaPath);
    const isLibraryMedia = /^\/api\/library\/projects\/[0-9a-f-]{36}\/(?:thumbnail|clips\/[0-9a-f-]+\/(?:thumbnail|video))$/i.test(mediaPath);
    const isTemplateEvidence = /^\/api\/template-analysis\/jobs\/tjob_[a-f0-9]{32}\/evidence\/reference_frame_[0-9]{3}$/i.test(mediaPath);
    const isTemplateSource = /^\/api\/template-analysis\/jobs\/tjob_[a-f0-9]{32}\/source$/i.test(mediaPath);
    if ((isStaticMedia || isLibraryMedia || isTemplateEvidence || isTemplateSource || isJobSource(mediaPath)) && sessionToken) {
        const mediaUrl = new URL(url, window.location.href);
        mediaUrl.searchParams.set('token', sessionToken);
        return mediaUrl.toString();
    }
    return url;
};
