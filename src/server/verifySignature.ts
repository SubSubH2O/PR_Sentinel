import crypto from "node:crypto";

export function verifySignature(signature: string, payload: string | Buffer, secret: string): boolean {
    if (!signature || !payload || !secret) {
        return false;
    }
    const hmac = crypto.createHmac("sha256", secret);
    hmac.update(payload);
    const digest = "sha256=" + hmac.digest("hex");
    // console.log("Expected digest:   ", digest);
    // console.log("Received signature:", signature);
    // console.log("Secret length:     ", secret.length);
    const signatureBuffer = Buffer.from(signature);
    const digestBuffer = Buffer.from(digest);

    // timingSafeEqual throws an error if buffer lengths differ!
    if (signatureBuffer.length !== digestBuffer.length) {
    return false;
    }

    return crypto.timingSafeEqual(signatureBuffer, digestBuffer);
}