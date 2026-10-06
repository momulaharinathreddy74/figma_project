// A tab that is not built yet. Marked as such, with what it will do (from the mockup).
export function Placeholder({ title, summary }: { title: string; summary: string }) {
  return (
    <div className="page page-narrow">
      <div className="page-head">
        <h1>{title}</h1>
        <p className="sub">{summary}</p>
      </div>
      <div className="placeholder" role="note">
        <span className="tag">Placeholder</span>
        <p><strong>{title}</strong> is not built yet. It comes in a later phase of the front end; nothing on this tab does anything.</p>
      </div>
    </div>
  );
}
