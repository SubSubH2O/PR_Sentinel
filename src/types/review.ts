export type ReviewCategory = "SECRET_LEAK" | "MISSING_ERROR_HANDLING" | "MISSING_TEST" | "SSRF_OR_PRIVATE_IP";

export interface ReviewComment {
    file: string;
    line?: number | undefined;
    category: ReviewCategory;
    message: string;
    suggestion?: string | undefined;
}
