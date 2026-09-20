export const REVIEW_SCHEMA = {
  type: "object",
  properties: {
    summary: {
      type: "string",
      description: "Brief summary of what was reviewed in the diff"
    },
    has_violations: {
      type: "boolean",
      description: "true if there are security leaks or unguarded operations; false if safe or already handled"
    },
    comments: {
      type: "array",
      items: {
        type: "object",
        properties: {
          file: { type: "string" },
          line: { type: "number" },
          category: {
            type: "string",
            enum: ["SECRET_LEAK", "MISSING_ERROR_HANDLING", "MISSING_TEST"]
          },
          message: { type: "string" },
          suggestion: { type: "string" }
        },
        required: ["file", "category", "message"]
      }
    }
  },
  required: ["summary", "has_violations", "comments"]
};