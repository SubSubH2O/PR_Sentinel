export type ReviewCategory = "SECRET_LEAK" | "MISSING_ERROR_HANDLING" | "MISSING_TEST"

export interface ReviewComment {
    file: string;
    line?: number;
    category: ReviewCategory;
    message: string;
    suggestion?: string;
}
