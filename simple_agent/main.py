import requests

tools = [
    {
        'type': 'function',
        'function': {
            'name': 'multiply',
            'description': 'Multiplies two numbers together.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'a': {
                        'type': 'number',
                        'description': 'The first number to multiply.'
                    },
                    'b': {
                        'type': 'number',
                        'description': 'The second number to multiply.'
                    }
                },
                'required': ['a', 'b']
            }
        }
    }
]

def multiply(a, b):
    """Multiplies two numbers together."""
    try:
        num_a = float(a)
        num_b = float(b)
        result = num_a * num_b
        # Return int if it's a whole number (e.g. 12.0 -> 12), else float
        return int(result) if result.is_integer() else result
    except (ValueError, TypeError) as e:
        return f"Error: Invalid numbers provided ({a}, {b}). Details: {e}"

# Tool dispatcher: maps string names to actual Python functions
available_tools = {
    'multiply': multiply,
}

def run_agent(prompt: str, max_steps: int = 5):
    """Runs the ReAct (Reason -> Act -> Observe) agent loop."""
    url = 'http://localhost:11434/api/chat'
    messages = [
        {
            'role': 'system',
            'content': 'You are a helpful assistant. Only use tools when calculations are required. If you can answer directly, do not call any tools.'
        },
        {'role': 'user', 'content': prompt}
    ]

    print(f"\n[User]: {prompt}")

    for step in range(max_steps):
        payload = {
            'model': 'llama3.2:3b',
            'messages': messages,
            'tools': tools,
            'stream': False
        }

        response = requests.post(url, json=payload)
        response.raise_for_status()
        res_data = response.json()
        assistant_message = res_data['message']

        # 1. Keep history intact: append assistant's message
        messages.append(assistant_message)

        # 2. Check: did the model request any tool calls?
        tool_calls = assistant_message.get('tool_calls')
        if not tool_calls:
            # Model has completed reasoning and output its final answer
            print(f"[Agent]: {assistant_message.get('content')}")
            return assistant_message.get('content')

        # 3. Model wants to use tools: execute them and report results
        for tool_call in tool_calls:
            func_name = tool_call['function']['name']
            arguments = tool_call['function']['arguments']
            print(f"  -> Agent requests tool: {func_name} with {arguments}")

            if func_name in available_tools:
                tool_func = available_tools[func_name]
                try:
                    tool_result = tool_func(**arguments)
                except Exception as e:
                    tool_result = f"Error executing '{func_name}': {e}. Please check parameters and retry."
            else:
                tool_result = f"Error: Unknown tool '{func_name}'"

            print(f"  <- Tool output returned to agent: {tool_result}")

            # 4. Append tool result to conversation history
            messages.append({
                'role': 'tool',
                'content': str(tool_result),
            })

    print("[Agent]: Hit maximum step limit.")
    return None


if __name__ == "__main__":
    run_agent("What is 3 * 4 * 5?")