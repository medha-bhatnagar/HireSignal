export interface SummaryResult {
  summary: string;
  technologies: string[];
}

export interface MatchResult {
  score: number; // 0 to 100
  explanation: string;
  found: string[];
  notFound: string[];
}

export type View = "summary" | "match";

/** Where one request stands. A single status rules out "loading and failed at once". */
export type Request<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "done"; result: T };
