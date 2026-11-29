export function AQISkeletonCard({ label }: { label: string }) {
  return (
    <section className="aqi-banner skeleton-card" role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      <div className="skeleton-gauge" aria-hidden="true" />
      <div style={{ flex: 1, minWidth: "210px" }} aria-hidden="true">
        <div className="skeleton-line skeleton-w-45" />
        <div className="skeleton-line skeleton-line-lg skeleton-w-70" />
        <div className="skeleton-line skeleton-w-85" />
        <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.6rem" }}>
          <div className="skeleton-pill" />
          <div className="skeleton-pill" />
          <div className="skeleton-pill" />
        </div>
      </div>
    </section>
  );
}

export function PlanSkeletonView({ label }: { label: string }) {
  return (
    <div role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      <AQISkeletonCard label={label} />
      <section className="card skeleton-card" aria-hidden="true">
        <div className="skeleton-line skeleton-w-45" />
        <div className="glance-grid" style={{ marginTop: "0.75rem" }}>
          <div className="skeleton-box" />
          <div className="skeleton-box" />
          <div className="skeleton-box" />
          <div className="skeleton-box" />
        </div>
      </section>
      <section className="card skeleton-card" aria-hidden="true">
        <div className="skeleton-line skeleton-w-55" />
        <div className="grid-2" style={{ marginTop: "0.75rem" }}>
          <div className="skeleton-box" />
          <div className="skeleton-box" />
        </div>
      </section>
    </div>
  );
}
