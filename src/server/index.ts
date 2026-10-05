import "dotenv/config";
import express from "express";
import { verifySignature } from "./verifySignature.js";
import {
  getPullRequestDiff,
  postReviewComment,
  getRepoFiles,
  getFileContent,
} from "./github.js";
import { reviewDiff } from "../engine/reviewer.js";
import { clearPrCache } from "../engine/reviewCache.js";

const app = express();

app.use(
  express.json({
    verify: (req: any, _res, buf) => {
      req.rawBody = buf;
    },
  })
);

// Map of active in-flight reviews keyed by prPrefix ('owner/repo#prNumber')
const inFlightReviews = new Map<string, AbortController>();

app.post("/webhook", async(req: any, res) => {
    const signature = req.headers["x-hub-signature-256"] as string;
    const event = req.headers["x-github-event"] as string;
    console.log(`[Webhook] Incoming request received. Event header: ${event || "none"}`);

    const secret = process.env.WEBHOOK_SECRET || process.env.GITHUB_WEBHOOK_SECRET || "";
    const isAuthentic = verifySignature(signature, req.rawBody, secret);
    if (!isAuthentic) {
        console.warn("[Webhook] Rejected: Invalid signature verification failed.");
        return res.status(401).send("Invalid signature");
    }
    console.log("[Webhook] Signature verified successfully.");

    if (event !== "pull_request") {
        console.log(`[Webhook] Ignored event '${event}': Not a pull_request event.`);
        return res.status(200).send("Ignored no-PR event");
    }

    const { action, repository, pull_request } = req.body;
    const owner = repository?.owner?.login;
    const repo = repository?.name;
    const pullNumber = pull_request?.number;
    const prPrefix = `${owner}/${repo}#${pullNumber}`;

    if (action === "closed") {
      clearPrCache(prPrefix);
      if (inFlightReviews.has(prPrefix)) {
        inFlightReviews.get(prPrefix)!.abort();
        inFlightReviews.delete(prPrefix);
      }
      console.log(`[Webhook] PR #${pullNumber} closed. Evicted cache entries.`);
      return res.status(200).send("Cache cleared for closed PR");
    }

    if (!["opened", "synchronize", "reopened"].includes(action)) {
        console.log(`[Webhook] Ignored action '${action}': Not an evaluated PR action.`);
        return res.status(200).send(`Ignored action: ${action}`);
    }

    // Cancel any existing in-flight run for this PR before starting a newer one
    if (inFlightReviews.has(prPrefix)) {
      console.log(`[Webhook] Superseding previous in-flight review for ${prPrefix}. Aborting...`);
      inFlightReviews.get(prPrefix)!.abort();
    }
    const abortController = new AbortController();
    inFlightReviews.set(prPrefix, abortController);

    console.log(`[Webhook] Accepted PR #${pullNumber} (Action: ${action}) on ${owner}/${repo}`);
    res.status(200).json({ status: "Processing review" });

    try {
        console.log(`[GitHub] Fetching diff for PR #${pullNumber}...`);
        const diff = await getPullRequestDiff(owner, repo, pullNumber);
        console.log(`[GitHub] Diff received (${diff.length} characters)`);

        if (abortController.signal.aborted) {
          console.log(`[Webhook] PR #${pullNumber} review aborted before engine execution.`);
          return;
        }

        const headSha = pull_request.head?.sha || "main";
        let cachedRepoFiles: Set<string> | null = null;
        const fetchFiles = async () => {
          if (!cachedRepoFiles) {
            console.log(`[GitHub] Fetching repository file tree @ ${headSha}...`);
            cachedRepoFiles = await getRepoFiles(owner, repo, headSha);
            console.log(`[GitHub] Indexed ${cachedRepoFiles.size} repository files.`);
          }
          return cachedRepoFiles;
        };

        console.log(`[Reviewer] Initiating review engine for PR #${pullNumber}...`);
        const comments = await reviewDiff(diff, {
          cacheKeyPrefix: prPrefix,
          signal: abortController.signal,
          checkFileExists: async (filePath: string) => {
            const files = await fetchFiles();
            return files.has(filePath);
          },
          getRepoFiles: fetchFiles,
          getFileContent: (filePath: string) => {
            console.log(`[GitHub] Reading context file: ${filePath}`);
            return getFileContent(owner, repo, filePath, headSha, 150);
          },
          maxContextFiles: 5,
        });

        if (abortController.signal.aborted) {
          console.log(`[Webhook] PR #${pullNumber} review aborted after engine execution. Skipping post.`);
          return;
        }

        console.log(`[Reviewer] Engine finished for PR #${pullNumber}. Total comments: ${comments.length}`);

        let reviewBody = "## PR Sentinel Review\n\n";
        if (comments.length === 0) {
        reviewBody += "**No secrets, unhandled I/O errors, or missing tests detected.**";
        } else {
        reviewBody += `**Found ${comments.length} issue(s):**\n\n`;
        for (const c of comments) {
            const lineInfo = c.line ? ` (Line ${c.line})` : "";
            reviewBody += `### [${c.category}] \`${c.file}\`${lineInfo}\n`;
            reviewBody += `> ${c.message}\n\n`;
            if (c.suggestion) {
            reviewBody += `**Suggestion:** ${c.suggestion}\n\n`;
            }
        }
        }

        console.log(`[GitHub] Posting review comment to PR #${pullNumber}...`);
        await postReviewComment(owner, repo, pullNumber, reviewBody);
        console.log(`[GitHub] Successfully posted review comment to PR #${pullNumber}`);
    } catch (error: any) {
        if (abortController.signal.aborted || error?.name === "AbortError") {
          console.log(`[Webhook] PR #${pullNumber} processing safely cancelled.`);
        } else {
          console.error(`[Error] Failed to process PR review for #${pullNumber}:`, error);
        }
    } finally {
        if (inFlightReviews.get(prPrefix) === abortController) {
          inFlightReviews.delete(prPrefix);
        }
    }
});


const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`PR Sentinel webhook server running on port ${PORT}`);
});