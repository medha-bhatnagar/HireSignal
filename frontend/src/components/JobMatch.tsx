import { exportMatch } from "../lib/pdf";
import type { MatchResult, Request } from "../types";
import { RequestView, Skills } from "./Panel";

const MAX_LENGTH = 10_000; // the backend refuses anything longer

interface JobMatchProps {
  username: string;
  jobDescription: string;
  request?: Request<MatchResult>;
  onChangeJob: (text: string) => void;
  onRun: () => void;
  onEdit: () => void;
}

export function JobMatch({ username, jobDescription, request, onChangeJob, onRun, onEdit }: JobMatchProps) {
  if (!request) {
    return (
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onRun();
        }}
      >
        <label htmlFor="job">Job description</label>
        <textarea
          id="job"
          required
          maxLength={MAX_LENGTH}
          placeholder="Paste the skills, level and technologies the job asks for"
          value={jobDescription}
          onChange={(event) => onChangeJob(event.target.value)}
        />
        <button className="action primary" disabled={!jobDescription.trim()}>
          Compare with {username}
        </button>
      </form>
    );
  }
  return (
    <RequestView request={request} loading="Comparing with the job description" onRetry={onRun}>
      {(result) => (
        <>
          <section className="card">
            <h2>AI match estimate</h2>
            <p className="score">
              <strong>{result.score}</strong> out of 100
            </p>
            <div className="bar" aria-hidden="true">
              <div style={{ width: `${result.score}%` }} />
            </div>
          </section>
          <Skills label="Found on the profile" skills={result.found} />
          <Skills label="Not found on the profile" skills={result.notFound} />
          <section className="card">
            <p>{result.explanation}</p>
          </section>
          <button className="action" onClick={onEdit}>
            Change job description
          </button>
          <button className="action" onClick={() => exportMatch(result, username)}>
            Export PDF
          </button>
        </>
      )}
    </RequestView>
  );
}
