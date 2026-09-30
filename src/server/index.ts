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

const app = express();

app.use(
  express.json({
    verify: (req: any, _res, buf) => {
      req.rawBody = buf;
    },
  })
);

app.post("/webhook", async(req: any, res) => {
    const signature = req.headers["x-hub-signature-256"] as string;
    // console.log("Received signature header:", signature);
    // console.log("Secret present in env:", Boolean(process.env.WEBHOOK_SECRET));
    // console.log("Raw body length:", req.rawBody?.length);
    const secret = process.env.WEBHOOK_SECRET || process.env.GITHUB_WEBHOOK_SECRET || "";
    const isAuthentic = verifySignature(signature, req.rawBody, secret);
    if (!isAuthentic) {
        return res.status(401).send("Invalid signature");
    }

    const event = req.headers["x-github-event"]
    if (event !== "pull_request") {
        return res.status(200).send("Ignored no-PR event");
    }

    const { action, repository, pull_request } = req.body;
    if (!["opened", "synchronize", "reopened"].includes(action)) {
        return res.status(200).send(`Ignored action: ${action}`);
    }

    res.status(200).json({ status: "Processing review" });

    try {
        const owner = repository.owner.login;
        const repo = repository.name;
        const pullNumber = pull_request.number;

        const diff = await getPullRequestDiff(owner, repo, pullNumber);
        const baseRef = pull_request.base?.ref || "main";
        const headSha = pull_request.head?.sha || "main";
        let cachedRepoFiles: Set<string> | null = null;
        const fetchFiles = async () => {
          if (!cachedRepoFiles) {
            cachedRepoFiles = await getRepoFiles(owner, repo, headSha);
          }
          return cachedRepoFiles;
        };

        const comments = await reviewDiff(diff, {
          checkFileExists: async (filePath: string) => {
            const files = await fetchFiles();
            return files.has(filePath);
          },
          getRepoFiles: fetchFiles,
          getFileContent: (filePath: string) => getFileContent(owner, repo, filePath, headSha, 150),
          maxContextFiles: 5,
        });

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

        await postReviewComment(owner, repo, pullNumber, reviewBody);
    } catch (error) {
        console.error("Failed to process PR review:", error);
    }
});


const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`PR Sentinel webhook server running on port ${PORT}`);
});