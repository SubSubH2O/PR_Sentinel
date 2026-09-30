import ipaddr from "ipaddr.js";
import type { ReviewComment } from "../types/review.js";
import { type FileDiffChunk, mapDiffLineToRealLine } from "./diffCleaner.js";

const IPV4_CANDIDATE_REGEX = /\b(?:\d{1,3}\.){3}\d{1,3}\b/g;
const METADATA_HOSTNAMES = [
  "metadata.google.internal",
  "metadata.tencentyun.com",
  "instance-data"
];
const LOCALHOST_REGEX = /\b(?:https?|wss?|mongodb|postgres|redis|amqp):\/\/localhost(?::\d+)?\b|\blocalhost:\d+\b/i;

export function isTestOrMockFile(filePath: string): boolean {
  const normalized = filePath.replace(/\\/g, "/");
  return (
    /(^|\/)(tests?|__tests__|mocks?)\//i.test(normalized) ||
    /\.(test|spec)\.[jt]sx?$/i.test(normalized)
  );
}

/**
 * Checks whether a file should be scanned for SSRF vulnerabilities.
 * Excludes documentation, JSON, configuration, test/mock suites, and scanner definition files.
 */
export function shouldScanForSsrf(filePath: string): boolean {
  const normalized = filePath.replace(/\\/g, "/");
  const isCode = /\.(ts|js|tsx|jsx)$/.test(normalized);
  if (!isCode) return false;

  // Skip tests, mocks, declaration files, and configs
  if (
    isTestOrMockFile(normalized) ||
    /\.d\.[jt]s$/.test(normalized) ||
    /\.config\.[jt]s$/.test(normalized)
  ) {
    return false;
  }

  // Skip rule engine definitions / detectors / prompts / schemas / constants to avoid flagging rule strings
  if (/(rules?|detectors?|prompts?|schemas?|constants?)\.[jt]sx?$/i.test(normalized)) {
    return false;
  }

  return true;
}

/**
 * Deterministic pre-LLM security gate to detect hardcoded private subnets,
 * cloud metadata targets, and development loopback addresses in PR diffs.
 */
export function detectSsrfAndPrivateIps(chunks: FileDiffChunk[]): ReviewComment[] {
  const comments: ReviewComment[] = [];

  for (const chunk of chunks) {
    if (!shouldScanForSsrf(chunk.file)) {
      continue;
    }

    const lines = chunk.rawDiff.split("\n");
    for (let diffLineIdx = 0; diffLineIdx < lines.length; diffLineIdx++) {
      const line = lines[diffLineIdx];
      if (!line || !line.startsWith("+") || line.startsWith("+++")) {
        continue;
      }

      const addedContent = line.slice(1).trim();
      if (
        addedContent.startsWith("//") ||
        addedContent.startsWith("/*") ||
        addedContent.startsWith("*")
      ) {
        continue;
      }

      const realLine = mapDiffLineToRealLine(chunk.rawDiff, diffLineIdx + 1);

      // 1. Cloud metadata hostnames
      for (const host of METADATA_HOSTNAMES) {
        if (addedContent.toLowerCase().includes(host)) {
          comments.push({
            file: chunk.file,
            line: realLine,
            category: "SSRF_OR_PRIVATE_IP",
            message: `[CRITICAL] Cloud metadata service hostname "${host}" detected. This is a severe SSRF risk that can expose instance credentials.`,
            suggestion: "Remove hardcoded cloud metadata endpoints or route requests through an isolated proxy with strict host allowlisting."
          });
          break;
        }
      }

      // 2. Localhost in production logic
      if (LOCALHOST_REGEX.test(addedContent)) {
        comments.push({
          file: chunk.file,
          line: realLine,
          category: "SSRF_OR_PRIVATE_IP",
          message: `[WARNING] Hardcoded "localhost" endpoint detected in production logic. This may fail in containerized environments and can introduce loopback SSRF risks.`,
          suggestion: "Use configurable environment variables (e.g. process.env.SERVICE_URL) instead of hardcoding localhost."
        });
        continue;
      }

      // 3. IPv4 Literals
      const matches = addedContent.match(IPV4_CANDIDATE_REGEX);
      if (!matches) continue;

      for (const candidate of matches) {
        if (!ipaddr.isValid(candidate)) continue;

        // Ignore common netmasks and wildcards
        if (
          candidate === "255.255.255.0" ||
          candidate === "255.255.255.255" ||
          candidate === "0.0.0.0"
        ) {
          continue;
        }

        const addr = ipaddr.parse(candidate);
        const range = addr.range();

        if (range === "linkLocal") {
          // AWS / GCP / Azure 169.254.x.x
          comments.push({
            file: chunk.file,
            line: realLine,
            category: "SSRF_OR_PRIVATE_IP",
            message: `[CRITICAL] Hardcoded link-local / cloud metadata IP "${candidate}" detected. Exposing metadata endpoints can allow SSRF attacks to steal cloud credentials.`,
            suggestion: "Never hardcode 169.254.x.x endpoints. Restrict outbound metadata requests at the infrastructure firewall level."
          });
        } else if (range === "private") {
          // RFC 1918: 10.x, 172.16-31.x, 192.168.x
          comments.push({
            file: chunk.file,
            line: realLine,
            category: "SSRF_OR_PRIVATE_IP",
            message: `[HIGH] Hardcoded private network IP "${candidate}" detected. Hardcoding internal subnets leaks network architecture and risks SSRF.`,
            suggestion: "Inject internal service endpoints via environment variables or service discovery rather than hardcoding IP addresses."
          });
        } else if (range === "loopback") {
          // 127.x.x.x
          comments.push({
            file: chunk.file,
            line: realLine,
            category: "SSRF_OR_PRIVATE_IP",
            message: `[WARNING] Hardcoded loopback IP "${candidate}" detected in production logic. This can fail in containerized deployments or allow internal service access.`,
            suggestion: "Use configurable environment variables instead of hardcoded loopback addresses."
          });
        }
      }
    }
  }

  return comments;
}
