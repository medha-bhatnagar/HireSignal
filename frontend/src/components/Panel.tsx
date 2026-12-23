import type { ReactNode } from "react";
import type { Request } from "../types";

/** A labeled row of skills. */
export function Skills({ label, skills }: { label: string; skills: string[] }) {
  if (skills.length === 0) return null;
  return (
    <section className="card">
      <h2>{label}</h2>
      <ul className="chips">
        {skills.map((skill) => (
          <li key={skill}>{skill}</li>
        ))}
      </ul>
    </section>
  );
}

/** Shows the right thing for each stage of a request. */
export function RequestView<T>({
  request,
  loading,
  onRetry,
  children,
}: {
  request: Request<T>;
  loading: string;
  onRetry: () => void;
  children: (result: T) => ReactNode;
}) {
  if (request.status === "loading") {
    return (
      <div className="card loading">
        <span className="spinner" aria-hidden="true" />
        <p>{loading}</p>
        <p className="muted">This can take up to a minute.</p>
      </div>
    );
  }
  if (request.status === "error") {
    return (
      <>
        <div className="card">
          <h2>Couldn't finish that</h2>
          <p>{request.message}</p>
        </div>
        <button className="action" onClick={onRetry}>
          Try again
        </button>
      </>
    );
  }
  return children(request.result);
}
