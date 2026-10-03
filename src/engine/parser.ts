import type { ReviewComment } from "../types/review.js";

export function parseReviewResponse(rawText: string): ReviewComment[] {
  const trimmed = rawText.trim();
  if (!trimmed) {
    return [];
  }

  // Find either outer object '{ ... }' or outer array '[ ... ]'
  const firstBrace = trimmed.indexOf("{");
  const lastBrace = trimmed.lastIndexOf("}");
  const firstBracket = trimmed.indexOf("[");
  const lastBracket = trimmed.lastIndexOf("]");

  let jsonString = "";
  if (firstBrace !== -1 && lastBrace !== -1 && (firstBracket === -1 || firstBrace < firstBracket)) {
    jsonString = trimmed.slice(firstBrace, lastBrace + 1);
  } else if (firstBracket !== -1 && lastBracket !== -1) {
    jsonString = trimmed.slice(firstBracket, lastBracket + 1);
  } else {
    return [];
  }

  try {
    const parsed = JSON.parse(jsonString);
    if (Array.isArray(parsed)) {
      return parsed;
    }
    if (parsed && typeof parsed === "object") {
      if (parsed.has_violations === false) {
        return [];
      }
      if (Array.isArray(parsed.comments)) {
        return parsed.comments.map((c: any) => ({
          file: c.file || c.file_path || "unknown",
          line: typeof c.line === "number" ? c.line : (typeof c.line_number === "number" ? c.line_number : undefined),
          category: c.category,
          message: c.message || c.description || "",
          suggestion: c.suggestion || c.suggested_fix || undefined,
        }));
      }
    }
    return [];
  } catch (error) {
    console.error("Failed to parse review JSON:", error);
    return [];
  }
}