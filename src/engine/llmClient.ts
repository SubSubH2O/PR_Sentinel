import "dotenv/config";

export interface LlmMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

export interface LlmJsonSchema {
  name: string;
  schema: Record<string, any>;
}

export interface LlmClientOptions {
  schema?: LlmJsonSchema;
  temperature?: number;
}

function getLlmConfig() {
  const baseUrl = process.env.LLM_BASE_URL?.trim();
  const model = process.env.LLM_MODEL?.trim();
  const apiKey = process.env.LLM_API_KEY?.trim() || "";

  if (!baseUrl) {
    throw new Error(
      "[Config Error] LLM_BASE_URL is not configured. Please define LLM_BASE_URL in your .env file (e.g. http://localhost:11434/v1 or https://api.openai.com/v1)."
    );
  }

  if (!model) {
    throw new Error(
      "[Config Error] LLM_MODEL is not configured. Please define LLM_MODEL in your .env file (e.g. qwen2.5-coder:3b or gpt-4o-mini)."
    );
  }

  return {
    baseUrl: baseUrl.replace(/\/+$/, ""),
    apiKey,
    model,
  };
}

/**
 * Universal OpenAI-compatible LLM client.
 * Enforces explicit configuration (Fail-Fast) without silent defaults.
 */
export async function callLlm(
  messages: LlmMessage[],
  options?: LlmClientOptions
): Promise<string> {
  const { baseUrl, apiKey, model } = getLlmConfig();

  const requestBody: Record<string, any> = {
    model,
    messages,
    temperature: options?.temperature ?? 0,
  };

  if (options?.schema) {
    requestBody.response_format = {
      type: "json_schema",
      json_schema: {
        name: options.schema.name,
        schema: options.schema.schema,
      },
    };
  }

  const endpoint = `${baseUrl}/chat/completions`;

  try {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (apiKey) {
      headers["Authorization"] = `Bearer ${apiKey}`;
    }

    const response = await fetch(endpoint, {
      method: "POST",
      headers,
      body: JSON.stringify(requestBody),
    });

    if (!response.ok) {
      const errorText = await response.text().catch(() => "");
      console.error(`LLM call failed with status ${response.status}: ${errorText}`);
      return "";
    }

    const data = await response.json();
    return data.choices?.[0]?.message?.content ?? "";
  } catch (error: any) {
    console.error(`Failed to connect to LLM at ${endpoint}:`, error.message);
    return "";
  }
}
