import { spawn } from "node:child_process";
import type { ReviewComment } from "../types/review.js";

interface GitleaksReportItem {
  RuleID: string;
  Description: string;
  StartLine: number;
  EndLine: number;
  Secret: string;
  File: string;
}

function safeJsonParse<T>(raw: string, fallback: T): T {
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function extractFileFromDiff(diff: string): string {
  const match = diff.match(/\+\+\+ b\/(.*)/);
  return match?.[1]?.trim() || "diff";
}

import { mapDiffLineToRealLine } from "./diffCleaner.js";

export function runGitleaks(diff: string, filePath?: string): Promise<ReviewComment[]> {
  return new Promise((resolve) => {
    const child = spawn(
      "gitleaks",
      ["detect", "--pipe", "-f", "json", "-r", "-", "--no-banner"],
      {
        stdio: ["pipe", "pipe", "ignore"] // Ignore stderr log banners, consume stdout JSON
      }
    );

    let stdoutData = "";

    child.stdout.on("data", (chunk: { toString(): string }) => {
      stdoutData += chunk.toString();
    });

    child.on("error", (err: Error) => {
      console.error("Gitleaks execution error:", err.message);
      resolve([]);
    });

    child.on("close", () => {
      const raw = stdoutData.trim();
      if (!raw || raw === "[]") {
        return resolve([]);
      }

      const fallbackFile = filePath || extractFileFromDiff(diff);
      const findings = safeJsonParse<GitleaksReportItem[]>(raw, []);
      const comments: ReviewComment[] = findings.map((item) => {
          const mappedLine = item.StartLine ? mapDiffLineToRealLine(diff, item.StartLine) : undefined;
          const comment: ReviewComment = {
            file: item.File || fallbackFile,
            category: "SECRET_LEAK",
            message: item.Description || `Secret detected: ${item.RuleID}`,
            suggestion: "Revoke this secret immediately and move credentials to a secure environment variable or secrets manager."
          };
          if (mappedLine) {
            comment.line = mappedLine;
          } else if (item.StartLine) {
            comment.line = item.StartLine;
          }
          return comment;
        });

        resolve(comments);
    });

    // Pipe the git diff directly into gitleaks stdin
    child.stdin.write(diff);
    child.stdin.end();
  });
}
