import { exportSummary } from "../lib/pdf";
import type { Request, SummaryResult } from "../types";
import { RequestView, Skills } from "./Panel";

interface SummaryProps {
  username: string;
  request?: Request<SummaryResult>;
  onRun: () => void;
}

export function Summary({ username, request, onRun }: SummaryProps) {
  if (!request) {
    return (
      <>
        <p className="muted">A short read on {username}'s public work and the technologies in it.</p>
        <button className="action primary" onClick={onRun}>
          Summarize {username}
        </button>
      </>
    );
  }
  return (
    <RequestView request={request} loading="Reading the profile" onRetry={onRun}>
      {(result) => (
        <>
          <section className="card">
            <h2>Summary</h2>
            <p>{result.summary}</p>
          </section>
          <Skills label="Technologies found" skills={result.technologies} />
          <button className="action" onClick={() => exportSummary(result, username)}>
            Export PDF
          </button>
        </>
      )}
    </RequestView>
  );
}
