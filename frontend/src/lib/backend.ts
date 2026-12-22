import type { ProfileData } from "../types";
import { API_URL } from "./config";
import { authenticatedFetch } from "./auth";

// Reads the username straight off the current tab's URL — no content
// script needed, since your backend fetches from the real GitHub API
// by username rather than scraping the rendered page.
async function getActiveTab(): Promise<chrome.tabs.Tab> {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) throw new Error("No active tab found");
  return tab;
}

export async function isOnGitHubProfile(): Promise<boolean> {
  const tab = await getActiveTab();
  return /^https:\/\/github\.com\/[^/]+\/?$/.test(tab.url ?? "");
}

export async function getUsernameFromTab(): Promise<string> {
  const tab = await getActiveTab();
  const match = (tab.url ?? "").match(/^https:\/\/github\.com\/([^/]+)\/?$/);
  if (!match) throw new Error("Not on a GitHub profile page");
  return match[1];
}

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

// GET /api/analyze/<username>/ — returns profile data AND the AI summary
// in one response, since your Django view generates both server-side.
export async function analyzeProfile(
  username: string
): Promise<{ profile: ProfileData; summary: string }> {
  const res = await authenticatedFetch(`${API_URL}/analyze/${encodeURIComponent(username)}/`);
  if (!res.ok) await throwForBadResponse(res, "Analyze request");
  const data = await res.json();

  const profile: ProfileData = {
    username: data.username,
    full_name: data.full_name,
    bio: data.bio,
    tech_stack: data.tech_stack ?? [],
    profile_image: data.profile_image,
    account_age: data.account_age,
  };

  return { profile, summary: data.ai_summary as string };
}

// POST /api/match/<username>/ — the view expects { "requirements": "..." }
// and returns { username, job_match, score }. The backend checks that the
// score is a whole number from 0 to 100.
export async function matchJob(
  username: string,
  jobDescription: string
): Promise<{ explanation: string; score: number }> {
  const res = await authenticatedFetch(`${API_URL}/match/${encodeURIComponent(username)}/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ requirements: jobDescription }),
  });
  if (!res.ok) await throwForBadResponse(res, "Match request");
  const data = await res.json();
  return { explanation: data.job_match as string, score: data.score as number };
}
