/**
 * Tool definitions and execution handlers for the PR Sentinel Investigation Agent.
 */

export interface AgentToolContext {
  getRepoFiles: () => Promise<Set<string>>;
  getFileContent: (path: string) => Promise<string | null>;
}

export interface ToolDefinition {
  type: "function";
  function: {
    name: string;
    description: string;
    parameters: Record<string, any>;
  };
}

/**
 * OpenAI-compatible tool specifications provided to the model.
 */
export const AGENT_TOOLS: ToolDefinition[] = [
  {
    type: "function",
    function: {
      name: "readFile",
      description: "Read a section of lines from any file in the repository to inspect definitions, signatures, or surrounding context.",
      parameters: {
        type: "object",
        properties: {
          path: {
            type: "string",
            description: "The repository-relative path to the file (e.g. 'src/auth/jwt.ts').",
          },
          startLine: {
            type: "integer",
            description: "Optional 1-based start line number to begin reading from. Defaults to 1.",
          },
          lineCount: {
            type: "integer",
            description: "Optional number of lines to read. Capped at 80 lines to conserve context. Defaults to 50.",
          },
        },
        required: ["path"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "searchRepo",
      description: "Find files and line occurrences matching a symbol name or code snippet across the repository.",
      parameters: {
        type: "object",
        properties: {
          query: {
            type: "string",
            description: "The symbol, function name, or keyword to search for (e.g. 'verifyToken').",
          },
        },
        required: ["query"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "submitReview",
      description: "Submit your final code review findings and comments when you are finished investigating. Call this to conclude your review.",
      parameters: {
        type: "object",
        properties: {
          summary: {
            type: "string",
            description: "Summary of review findings.",
          },
          has_violations: {
            type: "boolean",
            description: "true if genuine defects were found; false if clean.",
          },
          comments: {
            type: "array",
            description: "List of review comments. Empty if code is clean.",
            items: {
              type: "object",
              properties: {
                file: { type: "string" },
                line: { type: "integer" },
                category: {
                  type: "string",
                  enum: ["SECRET_LEAK", "MISSING_ERROR_HANDLING", "MISSING_TEST"],
                },
                message: { type: "string" },
                suggestion: { type: "string" },
              },
              required: ["file", "category", "message"],
            },
          },
        },
        required: ["summary", "has_violations", "comments"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "json",
      description: "Submit final review output matching the review schema.",
      parameters: {
        type: "object",
        properties: {
          summary: { type: "string" },
          has_violations: { type: "boolean" },
          comments: {
            type: "array",
            items: {
              type: "object",
              properties: {
                file: { type: "string" },
                line: { type: "integer" },
                category: {
                  type: "string",
                  enum: ["SECRET_LEAK", "MISSING_ERROR_HANDLING", "MISSING_TEST"],
                },
                message: { type: "string" },
                suggestion: { type: "string" },
              },
              required: ["file", "category", "message"],
            },
          },
        },
        required: ["summary", "has_violations", "comments"],
      },
    },
  },
];

/**
 * Executes a tool called by the agent and returns a safe observation string.
 * Never throws — always returns an informative message for the agent to inspect.
 */
export async function executeAgentTool(
  name: string,
  args: Record<string, any>,
  context: AgentToolContext
): Promise<string> {
  try {
    switch (name) {
      case "readFile":
        return await handleReadFile(args, context);
      case "searchRepo":
        return await handleSearchRepo(args, context);
      default:
        return `Error: Unknown tool '${name}'. Available tools: readFile, searchRepo.`;
    }
  } catch (err: any) {
    return `Error executing tool '${name}': ${err.message}`;
  }
}

async function handleReadFile(
  args: Record<string, any>,
  context: AgentToolContext
): Promise<string> {
  const rawPath = typeof args.path === "string" ? args.path.trim() : "";
  if (!rawPath) {
    return "Error: 'path' argument is required.";
  }

  const repoFiles = await context.getRepoFiles();

  // Normalize path matching (strip leading ./ or /)
  const normalizedPath = rawPath.replace(/^\.?\//, "");
  let matchedPath = repoFiles.has(normalizedPath) ? normalizedPath : null;

  if (!matchedPath) {
    // Attempt case-insensitive or extension-fuzzy match
    for (const f of repoFiles) {
      if (f.toLowerCase() === normalizedPath.toLowerCase()) {
        matchedPath = f;
        break;
      }
    }
  }

  if (!matchedPath) {
    // Provide up to 5 close matches in the same folder as a helpful hint
    const dir = normalizedPath.split("/").slice(0, -1).join("/");
    const candidates = Array.from(repoFiles)
      .filter((f) => dir && f.startsWith(dir))
      .slice(0, 5);
    const hint = candidates.length > 0 ? ` Nearby files: ${candidates.join(", ")}` : "";
    return `Error: File '${rawPath}' not found in repository.${hint}`;
  }

  const content = await context.getFileContent(matchedPath);
  if (content === null || content === undefined) {
    return `Error: Could not retrieve content for '${matchedPath}'.`;
  }

  const lines = content.split("\n");
  const totalLines = lines.length;
  const start = Math.max(1, parseInt(args.startLine, 10) || 1);
  const count = Math.min(80, Math.max(1, parseInt(args.lineCount, 10) || 50));
  const end = Math.min(totalLines, start + count - 1);

  const sliced = lines
    .slice(start - 1, end)
    .map((line, idx) => `${start + idx} | ${line}`)
    .join("\n");

  return `File: ${matchedPath} (Lines ${start}-${end} of ${totalLines})\n${sliced}`;
}

async function handleSearchRepo(
  args: Record<string, any>,
  context: AgentToolContext
): Promise<string> {
  const query = typeof args.query === "string" ? args.query.trim() : "";
  if (!query || query.length < 2) {
    return "Error: 'query' must be at least 2 characters.";
  }

  const repoFiles = await context.getRepoFiles();
  // Filter to searchable code files, skip assets, lockfiles, hidden directories
  const candidateFiles = Array.from(repoFiles).filter((f) =>
    /\.(ts|tsx|js|jsx|json|py|go|rs|rb|php)$/i.test(f) &&
    !f.includes("node_modules/") &&
    !f.includes(".git/")
  );

  const matches: string[] = [];
  const maxMatches = 10;

  // Search through up to 25 relevant files to protect token and API limits
  const filesToSearch = candidateFiles.slice(0, 25);

  for (const file of filesToSearch) {
    if (matches.length >= maxMatches) break;
    const content = await context.getFileContent(file);
    if (!content) continue;

    const lines = content.split("\n");
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (line !== undefined && line.includes(query)) {
        matches.push(`${file}:${i + 1} | ${line.trim()}`);
        if (matches.length >= maxMatches) break;
      }
    }
  }

  if (matches.length === 0) {
    return `No occurrences of '${query}' found in top searchable repository files.`;
  }

  return `Found ${matches.length} occurrence(s) of '${query}':\n${matches.join("\n")}`;
}
