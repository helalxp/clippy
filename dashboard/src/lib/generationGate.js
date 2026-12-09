// A local model or Gemini key supplies clip analysis. Publishing is separate.
export function requiresGenerationKey({ geminiKey, localLlm }) {
  return !geminiKey && !localLlm;
}
