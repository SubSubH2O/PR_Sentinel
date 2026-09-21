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
    if (line.startsWith("+")) {
      codeLines.push(line.slice(1));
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
