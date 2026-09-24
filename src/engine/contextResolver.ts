/**
 * Context Resolver Engine
 * Extracts and resolves referenced local files to enrich AI code review context.
 */

import path from "node:path";

export interface LocalImportReference {
  path: string;
  symbols: string[];
}

/**
 * Extracts local relative import paths along with imported symbol names from added lines.
 * Handles single-line ESM, multi-line ESM, default imports, and CJS require.
 */
export function extractLocalImportsWithSymbols(rawDiff: string): LocalImportReference[] {
  const addedLines: string[] = [];
  for (const line of rawDiff.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) {
      addedLines.push(line.slice(1));
    }
  }
  const addedText = addedLines.join("\n");
  const importMap = new Map<string, Set<string>>();

  // 1. ESM: (import|export) ... from './path'
  const esmRegex = /(?:import|export)\s+([\s\S]*?)\s+from\s+['"](\.{1,2}\/[^'"]+)['"]/g;
  let match: RegExpExecArray | null;
  while ((match = esmRegex.exec(addedText)) !== null) {
    const rawClause = match[1];
    const importPath = match[2];
    if (!rawClause || !importPath) continue;

    const clause = rawClause.trim();

    if (!importMap.has(importPath)) {
      importMap.set(importPath, new Set());
    }
    const symbolSet = importMap.get(importPath)!;

    if (clause.includes("{")) {
      const braceContent = clause.slice(clause.indexOf("{") + 1, clause.lastIndexOf("}"));
      for (const rawSym of braceContent.split(",")) {
        const sym = rawSym.trim().split(/\s+as\s+/)[0]?.trim();
        if (sym) symbolSet.add(sym);
      }
    } else {
      const sym = clause.replace(/^\*\s+as\s+/, "").trim();
      if (sym && !sym.includes("{")) {
        symbolSet.add(sym);
      }
    }
  }

  // 2. CommonJS: const ... = require('./path')
  const cjsRegex = /(?:const|let|var)\s+([\s\S]*?)\s*=\s*require\(\s*['"](\.{1,2}\/[^'"]+)['"]\s*\)/g;
  while ((match = cjsRegex.exec(addedText)) !== null) {
    const rawClause = match[1];
    const importPath = match[2];
    if (!rawClause || !importPath) continue;

    const clause = rawClause.trim();

    if (!importMap.has(importPath)) {
      importMap.set(importPath, new Set());
    }
    const symbolSet = importMap.get(importPath)!;

    if (clause.includes("{")) {
      const braceContent = clause.slice(clause.indexOf("{") + 1, clause.lastIndexOf("}"));
      for (const rawSym of braceContent.split(",")) {
        const sym = rawSym.trim().split(/\s+as\s+/)[0]?.trim();
        if (sym) symbolSet.add(sym);
      }
    } else {
      const sym = clause.trim();
      if (sym) symbolSet.add(sym);
    }
  }

  return Array.from(importMap.entries()).map(([path, symbols]) => ({
    path,
    symbols: Array.from(symbols),
  }));
}

/**
 * Extracts a smart window around imported symbols from file content.
 * If file is small (<= maxTotalLines), returns the entire file.
 * If file is large, finds the symbols and takes a 50-line window around each.
 */
export function sliceContextSnippet(
  content: string,
  symbols: string[],
  maxTotalLines = 150
): string {
  const lines = content.split("\n");
  if (lines.length <= maxTotalLines) {
    return content;
  }

  const snippetLines = new Set<number>();
  for (const sym of symbols) {
    const idx = lines.findIndex((l) => l.includes(sym));
    if (idx !== -1) {
      const start = Math.max(0, idx - 5);
      const end = Math.min(lines.length, idx + 45);
      for (let i = start; i < end; i++) {
        snippetLines.add(i);
      }
    }
  }

  if (snippetLines.size === 0) {
    return lines.slice(0, maxTotalLines).join("\n");
  }

  const sorted = Array.from(snippetLines).sort((a, b) => a - b);
  const result: string[] = [];
  let prev = -1;

  for (const lineIdx of sorted) {
    const lineContent = lines[lineIdx];
    if (lineContent === undefined) continue;

    if (prev !== -1 && lineIdx > prev + 1) {
      result.push("// ... [skipped lines] ...");
    }
    result.push(lineContent);
    prev = lineIdx;
  }

  return result.join("\n");
}


/**
 * Extracts local relative import paths from added/modified lines in a diff.
 * Captures both ESM `from './...'` and CJS `require('./...')`.
 */
export function extractLocalImports(rawDiff: string): string[] {
  const importRegex = /(?:from\s+|require\()\s*['"](\.{1,2}\/[^'"]+)['"]/;
  const imports = new Set<string>();

  for (const line of rawDiff.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) {
      const match = line.match(importRegex);
      if (match && match[1]) {
        imports.add(match[1]);
      }
    }
  }

  return Array.from(imports);
}


/**
 * Resolves a local relative import string to an actual existing file path in the repo.
 * Handles TypeScript ESM `.js` import quirks and directory index resolution.
 */
export function resolveImportToFile(
  sourceFile: string,
  importPath: string,
  repoFiles: Set<string>
): string | null {
  const dir = path.posix.dirname(sourceFile);
  const rawBasePath = path.posix.normalize(path.posix.join(dir, importPath));

  // If the raw path directly matches (e.g. static assets, exact matches)
  if (repoFiles.has(rawBasePath)) {
    return rawBasePath;
  }

  // Strip extension to handle TS ESM quirk where code imports './prompts.js' but file is 'prompts.ts'
  const cleanBasePath = rawBasePath.replace(/\.(?:[cm]?[jt]sx?)$/, "");

  const candidates = [
    `${cleanBasePath}.ts`,
    `${cleanBasePath}.tsx`,
    `${cleanBasePath}.js`,
    `${cleanBasePath}.jsx`,
    `${cleanBasePath}/index.ts`,
    `${cleanBasePath}/index.tsx`,
    `${cleanBasePath}/index.js`,
    `${cleanBasePath}/index.jsx`,
  ];

  for (const candidate of candidates) {
    if (repoFiles.has(candidate)) {
      return candidate;
    }
  }

  return null;
}

