import type { MatchResult, SummaryResult } from "../types";
import { API_URL } from "./config";
import { authenticatedFetch } from "./auth";

// Reads the Retry-After header a 429 response sends (see
// common/ratelimit.py) and turns it into a friendly, specific message
// instead of a generic "request failed" — this is the moment to nudge an
// anonymous user toward signing in for a higher limit.
async function throwForBadResponse(res: Response, action: string): Promise<never> {
  if (res.status === 429) {
    const retryAfterSeconds = Number(res.headers.get("Retry-After") ?? "3600");
    const minutes = Math.max(1, Math.round(retryAfterSeconds / 60));
    throw new Error(
      `You've hit the hourly limit. Try again in about ${minutes} minute${
        minutes === 1 ? "" : "s"
      }, or sign in with GitHub for a higher limit.`
    );
  }
  // The backend explains most failures, such as a profile that doesn't exist.
  const body = await res.json().catch(() => null);
  throw new Error(typeof body?.error === "string" ? body.error : `${action} failed (${res.status})`);
}

// GET /api/analyze/<username>/ — the backend returns the profile and its AI
// summary in one response.
export async function analyzeProfile(username: string): Promise<SummaryResult> {
  const res = await authenticatedFetch(`${API_URL}/analyze/${encodeURIComponent(username)}/`);
  if (!res.ok) await throwForBadResponse(res, "Analyze request");
  const data = await res.json();
  return { summary: data.ai_summary, technologies: [...new Set<string>(data.tech_stack ?? [])] };
}

// POST /api/match/<username>/ — the backend checks that the score is a whole
// number from 0 to 100 and that both lists contain only text.
export async function matchJob(username: string, jobDescription: string): Promise<MatchResult> {
  const res = await authenticatedFetch(`${API_URL}/match/${encodeURIComponent(username)}/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ requirements: jobDescription }),
  });
  if (!res.ok) await throwForBadResponse(res, "Match request");
  const data = await res.json();
  return {
    score: data.score,
    explanation: data.job_match,
    found: data.found,
    notFound: data.not_found,
  };
}
