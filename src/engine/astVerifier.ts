export interface CodeVerificationResult {
  valid: boolean;
  reason?: string;
}

/**
 * Checks whether an unhandled operation (e.g. JSON.parse, fetch)
 * is legitimately unhandled in the source code or diff chunk.
 * 
 * Rules:
 * 1. If the LLM message flags an operation that does NOT exist
 *    in the source snippet, reject it as a hallucination.
 * 2. If the operation exists but is enclosed inside a try { ... } block,
 *    reject it as a false positive.
 */
export function verifyMissingErrorHandling(
  sourceCode: string,
  message: string,
  _claimedLine?: number
): CodeVerificationResult {
  const mentionsJsonParse = /JSON\.parse/i.test(message);
  const mentionsFetch = /\bfetch\b/i.test(message);
  const mentionsFs = /\bfs\.(readFileSync|writeFileSync|promises)/i.test(message);

  if (!mentionsJsonParse && !mentionsFetch && !mentionsFs) {
    return { valid: true };
  }

  // Regex patterns to find occurrences in code
  const targetPatterns: RegExp[] = [];
  if (mentionsJsonParse) targetPatterns.push(/JSON\.parse\s*\(/);
  if (mentionsFetch) targetPatterns.push(/(?:^|[^a-zA-Z0-9_$])fetch\s*\(/);
  if (mentionsFs) targetPatterns.push(/fs\.(?:readFileSync|writeFileSync|promises)\s*\(/);

  const lines = sourceCode.split(/\r?\n/);
  let foundTarget = false;
  let allTargetGuarded = true;

  // Track brace depth of active try blocks
  let inTryBlock = false;
  let tryBraceDepth = 0;
  let currentBraceDepth = 0;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    // Strip comments to prevent false brace counting
    const line = rawLine.replace(/\/\/.*$/, "").replace(/\/\*.*?\*\//g, "");

    // Detect try statement
    if (/\btry\s*\{/.test(line)) {
      inTryBlock = true;
      tryBraceDepth = currentBraceDepth;
    }

    // Check if target operation is present on this line
    for (const pattern of targetPatterns) {
      if (pattern.test(line)) {
        foundTarget = true;
        if (!inTryBlock) {
          allTargetGuarded = false;
        }
      }
    }

    // Track braces
    for (const char of line) {
      if (char === "{") {
        currentBraceDepth++;
      } else if (char === "}") {
        currentBraceDepth--;
        if (inTryBlock && currentBraceDepth <= tryBraceDepth) {
          inTryBlock = false;
        }
      }
    }
  }

  // 1. If the claimed call isn't even in the code snippet:
  if (!foundTarget) {
    return {
      valid: false,
      reason: "Claimed operation not found in code snippet (hallucination).",
    };
  }

  // 2. If all instances are already enclosed in try blocks:
  if (allTargetGuarded) {
    return {
      valid: false,
      reason: "Claimed operation is already wrapped inside a try/catch block.",
    };
  }

  return { valid: true };
}
