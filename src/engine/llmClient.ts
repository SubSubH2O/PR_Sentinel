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

/**
 * Universal OpenAI-compatible LLM client.
 * Supports Local Ollama (/v1), OpenAI, Gemini, Groq, DeepSeek, vLLM.
 */
export async function callLlm(
  messages: LlmMessage[],
  options?: LlmClientOptions
): Promise<string> {
  const baseUrl = (process.env.LLM_BASE_URL || "http://localhost:11434/v1").replace(/\/+$/, "");
  const apiKey = process.env.LLM_API_KEY || "ollama";
  const model = process.env.LLM_MODEL || "qwen2.5-coder:3b";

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
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiKey}`,
      },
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
