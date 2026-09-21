export interface FileDiffChunk {
  file: string;
  rawDiff: string;
}

const IGNORED_EXTENSIONS = [
  "package-lock.json",
  "pnpm-lock.yaml",
  "yarn.lock",
  ".min.js",
  ".min.css",
  ".map",
  ".svg",
  ".png",
  ".jpg",
  ".jpeg",
  ".ico"
];

export function isIgnoredFile(filePath: string): boolean {
  return IGNORED_EXTENSIONS.some((ext) => filePath.endsWith(ext));
}

export function splitDiffIntoFiles(multiFileDiff: string): FileDiffChunk[] {
  if (!multiFileDiff.trim()) return [];

  const chunks: FileDiffChunk[] = [];
  const lines = multiFileDiff.split("\n");
  let currentFile: string | null = null;
  let currentLines: string[] = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("diff --git")) {
      if (currentFile && currentLines.length > 0) {
        chunks.push({
          file: currentFile,
          rawDiff: currentLines.join("\n"),
        });
      }
      currentLines = [line];
      currentFile = null;
      continue;
    }

    if (line.startsWith("+++ b/")) {
      currentFile = line.replace("+++ b/", "").trim();
    } else if (line.startsWith("--- a/") && !currentFile) {
      currentFile = line.replace("--- a/", "").trim();
    }

    currentLines.push(line);
  }

  if (currentFile && currentLines.length > 0) {
    chunks.push({
      file: currentFile,
      rawDiff: currentLines.join("\n"),
    });
  } else if (chunks.length === 0 && multiFileDiff.trim().length > 0) {
    // Single snippet fallback
    const match = multiFileDiff.match(/\+\+\+ b\/(.*)/);
    chunks.push({
      file: match?.[1]?.trim() || "unknown",
      rawDiff: multiFileDiff,
    });
  }

  return chunks;
}

export function mapDiffLineToRealLine(diff: string, diffLineNumber: number): number | undefined {
  const lines = diff.split("\n");
  let currentRealLine = 0;
  let inHunk = false;

  for (let i = 0; i < lines.length && i < diffLineNumber; i++) {
    const line = lines[i];
    const hunkMatch = line.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunkMatch) {
      currentRealLine = parseInt(hunkMatch[1], 10) - 1;
      inHunk = true;
      continue;
    }

    if (inHunk) {
      if (line.startsWith("+") || !line.startsWith("-")) {
        currentRealLine++;
      }
    }
  }

  return currentRealLine > 0 ? currentRealLine : undefined;
}

export function cleanDiffForModel(diff: string): string {
  const lines = diff.split("\n");
  let file = "unknown";
  const codeLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("+++ b/")) {
      file = line.replace("+++ b/", "").trim();
      continue;
    }

    // Ignore Git metadata headers
    if (
      line.startsWith("diff --git") ||
      line.startsWith("index ") ||
      line.startsWith("--- ") ||
      line.startsWith("@@")
    ) {
      continue;
    }

    // Strip leading '+' marker for added lines so the model sees valid language syntax
    const cleanContent = line.startsWith("+") ? line.slice(1) : line;
    const trimmedContent = cleanContent.trim();

    // Ignore comment lines from AI logic review (comments do not execute at runtime)
    if (
      trimmedContent.startsWith("//") ||
      trimmedContent.startsWith("/*") ||
      trimmedContent.startsWith("*")
    ) {
      continue;
    }

    if (line.startsWith("+")) {
      codeLines.push(cleanContent);
    } else if (line.startsWith("-")) {
      // Omit removed lines from clean review view
      continue;
    } else {
      // Context lines
      codeLines.push(line);
    }
  }

  return `File: ${file}\nCode:\n${codeLines.join("\n").trim()}`;
}
