export default function DeferredFeature({ title }) {
  return (
    <section className="h-full overflow-y-auto p-4 sm:p-6 md:p-10" aria-labelledby="deferred-feature-title">
      <div className="max-w-4xl mx-auto">
        <h1 id="deferred-feature-title" className="font-display text-3xl text-ink">{title}</h1>
        <p className="mt-3 text-muted">Under investigation. This feature is not available in the current prototype.</p>
      </div>
    </section>
  );
}
