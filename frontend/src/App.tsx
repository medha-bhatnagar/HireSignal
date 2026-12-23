import { useState } from "react";
import { Account } from "./components/Account";
import { JobMatch } from "./components/JobMatch";
import { Summary } from "./components/Summary";
import { analyzeProfile, matchJob } from "./lib/backend";
import { useCurrentProfile } from "./lib/profile";
import type { MatchResult, Request, SummaryResult, View } from "./types";

export default function App() {
  const username = useCurrentProfile();
  const [view, setView] = useState<View>("summary");
  // Kept between profiles, because people compare several candidates with one job.
  const [jobDescription, setJobDescription] = useState("");
  // Each request is saved under exactly what was asked, so a slow reply can't show
  // up under another person or job, and going back to one shows its result again.
  const [requests, setRequests] = useState<Record<string, Request<unknown> | undefined>>({});
  const summaryKey = `summary ${username}`;
  const matchKey = `match ${username} ${jobDescription}`;

  function save(key: string, request?: Request<unknown>) {
    setRequests((all) => ({ ...all, [key]: request }));
  }

  async function run(key: string, ask: () => Promise<unknown>) {
    save(key, { status: "loading" });
    try {
      save(key, { status: "done", result: await ask() });
    } catch (err) {
      // fetch() reports a server it can't reach as a TypeError.
      const offline = err instanceof TypeError;
      const message = !offline && err instanceof Error ? err.message : "HireSignal's server isn't answering. Try again soon.";
      save(key, { status: "error", message });
    }
  }

  return (
    <>
      <header>
        <h1>HireSignal</h1>
        {username && <span>{username}</span>}
      </header>
      <main>
        {username ? (
          <>
            <nav aria-label="HireSignal tools">
              <button aria-pressed={view === "summary"} onClick={() => setView("summary")}>
                Summary
              </button>
              <button aria-pressed={view === "match"} onClick={() => setView("match")}>
                Job match
              </button>
            </nav>
            <div aria-live="polite">
              {view === "summary" ? (
                <Summary
                  username={username}
                  request={requests[summaryKey] as Request<SummaryResult> | undefined}
                  onRun={() => void run(summaryKey, () => analyzeProfile(username))}
                />
              ) : (
                <JobMatch
                  username={username}
                  jobDescription={jobDescription}
                  request={requests[matchKey] as Request<MatchResult> | undefined}
                  onChangeJob={setJobDescription}
                  onRun={() => void run(matchKey, () => matchJob(username, jobDescription))}
                  onEdit={() => save(matchKey)}
                />
              )}
            </div>
          </>
        ) : (
          <p className="card">Open someone's GitHub profile, and HireSignal will be ready beside it.</p>
        )}
      </main>
      <Account />
    </>
  );
}
