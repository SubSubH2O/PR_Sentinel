import { verifyMissingErrorHandling } from "../src/engine/astVerifier.js";

function assert(condition: boolean, message: string) {
  if (!condition) {
    console.error(`❌ FAIL: ${message}`);
    process.exit(1);
  }
  console.log(`✔ PASS: ${message}`);
}

console.log("=== Testing AST Verifier ===");

// 1. Unguarded JSON.parse should be VALID
const unguardedCode = `
export function handleUser(raw: string) {
  const data = JSON.parse(raw);
  return data;
}
`;
const r1 = verifyMissingErrorHandling(unguardedCode, "JSON.parse called without try/catch");
assert(r1.valid === true, "Unguarded JSON.parse correctly identified as valid finding");

// 2. Guarded JSON.parse inside try/catch should be REJECTED (false positive)
const guardedCode = `
export function handleUser(raw: string) {
  try {
    const data = JSON.parse(raw);
    return data;
  } catch (err) {
    return null;
  }
}
`;
const r2 = verifyMissingErrorHandling(guardedCode, "JSON.parse called without try/catch");
assert(r2.valid === false, "Guarded JSON.parse correctly rejected as already enclosed in try/catch");

// 3. Guarded fetch inside try/catch retry loop should be REJECTED
const retryLoopCode = `
async function callApi(url: string) {
  let attempts = 0;
  while (attempts < 3) {
    attempts++;
    try {
      const res = await fetch(url);
      return res;
    } catch (e) {
      continue;
    }
  }
}
`;
const r3 = verifyMissingErrorHandling(retryLoopCode, "fetch called without try/catch");
assert(r3.valid === false, "fetch inside retry try/catch correctly rejected as already guarded");

// 4. Hallucinated call not present in code snippet should be REJECTED
const noFetchCode = `
export function computeSum(a: number, b: number) {
  return a + b;
}
`;
const r4 = verifyMissingErrorHandling(noFetchCode, "fetch is called without try/catch");
assert(r4.valid === false, "Hallucinated fetch correctly rejected because fetch is absent");

console.log("🎉 All AST Verifier unit tests passed!");
