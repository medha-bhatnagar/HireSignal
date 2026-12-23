import { jsPDF } from "jspdf";
import type { MatchResult, SummaryResult } from "../types";

const LEFT = 20;
const BOTTOM = 275;

/**
 * The PDF font only has Western European characters, and one it doesn't have
 * garbles the whole line. AI text often uses special hyphens and spaces, so swap
 * those for plain ones and mark anything else that can't be printed.
 */
function printable(text: string) {
  return text
    .replace(/[\u2010-\u2012\u2212]/g, "-")
    .replace(/\s/g, " ")
    .replace(/[\u200b\u200c\u2060]|\u200d|\ufe0f/g, "")
    .normalize("NFKC")
    .replace(/[^\x20-\x7e\xa1-\xff\u2013\u2014\u2018\u2019\u201c\u201d\u2022\u20ac]/gu, "?");
}

function start(title: string, username: string) {
  const doc = new jsPDF();
  let y = 20;
  /** Writes wrapped text and moves to a new page when this one is full. */
  function write(text: string, size = 11) {
    doc.setFontSize(size);
    const lineHeight = size * 0.5;
    for (const line of doc.splitTextToSize(printable(text), 170) as string[]) {
      if (y > BOTTOM) {
        doc.addPage();
        y = 20;
      }
      doc.text(line, LEFT, y);
      y += lineHeight;
    }
    y += 4;
  }
  write(title, 18);
  write(`Profile: github.com/${username}`);
  return { doc, write };
}

const NOTE = "AI estimate based on public GitHub activity. Not a hiring decision.";

export function exportSummary({ summary, technologies }: SummaryResult, username: string) {
  const { doc, write } = start("GitHub profile summary", username);
  write(summary);
  if (technologies.length > 0) write(`Technologies found: ${technologies.join(", ")}`);
  write(NOTE, 9);
  doc.save(`hiresignal-summary-${username}.pdf`);
}

export function exportMatch({ score, explanation, found, notFound }: MatchResult, username: string) {
  const { doc, write } = start("Job match report", username);
  write(`AI match estimate: ${score} out of 100`, 14);
  if (found.length > 0) write(`Found on the profile: ${found.join(", ")}`);
  if (notFound.length > 0) write(`Not found on the profile: ${notFound.join(", ")}`);
  write(explanation);
  write(NOTE, 9);
  doc.save(`hiresignal-match-${username}.pdf`);
}
