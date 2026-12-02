// A local model or Gemini key supplies clip analysis. Publishing is separate.
export function requiresGenerationKey({ billingEnabled, geminiKey, localLlm }) {
  return !billingEnabled && !geminiKey && !localLlm;
}
