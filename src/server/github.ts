import { Octokit } from "octokit";

export const octokit = new Octokit({
    auth: process.env.GITHUB_TOKEN,
});

export async function getPullRequestDiff(
    owner: string,
    repo: string,
    pullNumber: number
): Promise<string> {
    const response = await octokit.rest.pulls.get({
        owner,
        repo,
        pull_number: pullNumber,
        headers: {
            accept: "application/vnd.github.v3.diff",
        },
    });

    return response.data as unknown as string;
}

export async function postReviewComment(
  owner: string,
  repo: string,
  pullNumber: number,
  body: string
): Promise<void> {
  await octokit.rest.issues.createComment({
    owner,
    repo,
    issue_number: pullNumber,
    body,
  });
}

export async function checkRepoFileExists(
  owner: string,
  repo: string,
  filePath: string,
  ref?: string
): Promise<boolean> {
  try {
    await octokit.rest.repos.getContent({
      owner,
      repo,
      path: filePath,
      ...(ref ? { ref } : {}),
    });
    return true;
  } catch (error: any) {
    if (error.status === 404) {
      return false;
    }
    console.error(`Failed to check repo file existence for ${filePath}:`, error.message);
    return false;
  }
}

/**
 * Fetches the entire repository file tree at a given commit/branch SHA in 1 API call.
 */
export async function getRepoFiles(
  owner: string,
  repo: string,
  treeSha: string
): Promise<Set<string>> {
  const { data } = await octokit.rest.git.getTree({
    owner,
    repo,
    tree_sha: treeSha,
    recursive: "1",
  });

  const files = new Set<string>();
  for (const item of data.tree) {
    if (item.path && item.type === "blob") {
      files.add(item.path);
    }
  }
  return files;
}

/**
 * Fetches a file's content, decodes base64, and truncates to maxLines (default 100).
 */
export async function getFileContent(
  owner: string,
  repo: string,
  filePath: string,
  ref?: string,
  maxLines: number = 100
): Promise<string | null> {
  try {
    const { data } = await octokit.rest.repos.getContent({
      owner,
      repo,
      path: filePath,
      ...(ref ? { ref } : {}),
    });

    if ("content" in data && typeof data.content === "string") {
      const decoded = Buffer.from(data.content, "base64").toString("utf-8");
      const lines = decoded.split("\n").slice(0, maxLines);
      return lines.join("\n");
    }
    return null;
  } catch (error: any) {
    if (error.status === 404) {
      return null;
    }
    console.error(`Failed to fetch file content for ${filePath}:`, error.message);
    return null;
  }
}