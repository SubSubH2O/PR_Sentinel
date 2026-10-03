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
      "[Config Error] LLM_BASE_URL is not configured. Please define LLM_BASE_URL in your .env file (e.g. https://api.openai.com/v1)."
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

  let finalMessages = [...messages];
  if (options?.schema) {
    if (baseUrl.includes("groq.com")) {
      requestBody.response_format = { type: "json_object" };
      const hasJsonWord = messages.some((m) => m.content.toLowerCase().includes("json"));
      if (!hasJsonWord) {
        finalMessages.push({
          role: "system",
          content: "You must return a valid JSON object matching the requested schema.",
        });
      }
    } else {
      requestBody.response_format = {
        type: "json_schema",
        json_schema: {
          name: options.schema.name,
          schema: options.schema.schema,
        },
      };
    }
  }

  requestBody.messages = finalMessages;

  const endpoint = `${baseUrl}/chat/completions`;

  try {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (apiKey) {
      headers["Authorization"] = `Bearer ${apiKey}`;
    }

    let response: Response | null = null;
    let attempts = 0;
    const maxAttempts = 3;

    while (attempts < maxAttempts) {
      attempts++;
      try {
        response = await fetch(endpoint, {
          method: "POST",
          headers,
          body: JSON.stringify(requestBody),
        });
      } catch (networkErr: any) {
        if (attempts >= maxAttempts) {
          console.error(`[LLM] Network error reaching ${endpoint}:`, networkErr.message);
          return "";
        }
        console.warn(`[LLM] Network error: ${networkErr.message}. Retrying (Attempt ${attempts}/${maxAttempts})...`);
        await new Promise((resolve) => setTimeout(resolve, 2000));
        continue;
      }

      if (response.status === 429) {
        const retryAfterSec = parseFloat(response.headers.get("retry-after") || "3.5");
        const waitMs = Math.max(3000, Math.ceil(retryAfterSec * 1000));
        console.log(`[LLM] Hit rate limit (429). Retrying in ${(waitMs / 1000).toFixed(1)}s (Attempt ${attempts}/${maxAttempts})...`);
        await new Promise((resolve) => setTimeout(resolve, waitMs));
        continue;
      }

      break;
    }

    if (!response || !response.ok) {
      const errorText = response ? await response.text().catch(() => "") : "No response";
      console.error(`LLM call failed with status ${response?.status ?? "unknown"}: ${errorText}`);
      return "";
    }

    const data = await response.json();
    return data.choices?.[0]?.message?.content ?? "";
  } catch (error: any) {
    console.error(`Failed to connect to LLM at ${endpoint}:`, error.message);
    return "";
  }
}
