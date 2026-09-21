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
