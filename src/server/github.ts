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