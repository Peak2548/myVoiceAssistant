"""LLM brain using Gemini with tool calling support."""
import time
from datetime import datetime
from typing import Callable, List, Optional

from google import genai
from google.genai import types

import config
from tools import execute_tool, get_tools


def _to_schema(spec: dict) -> types.Schema:
    """Convert a JSON-schema-style dict into a Gemini Schema (recursive)."""
    kwargs = {"type": spec.get("type", "string").upper()}
    if "description" in spec:
        kwargs["description"] = spec["description"]
    if "enum" in spec:
        kwargs["enum"] = spec["enum"]
    if "properties" in spec:
        kwargs["properties"] = {k: _to_schema(v) for k, v in spec["properties"].items()}
    if "required" in spec:
        kwargs["required"] = spec["required"]
    return types.Schema(**kwargs)


def _build_tools() -> types.Tool:
    return types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=_to_schema(t["parameters"]),
        )
        for t in get_tools()
    ])


class VoiceAssistantLLM:
    """Gemini-powered LLM with tool calling for the voice assistant."""

    def __init__(self):
        self.client = None
        self._key = None
        self.conversation_history: List[types.Content] = []
        # Optional callback(name, args, result) fired after each tool runs
        self.on_tool: Optional[Callable[[str, dict, str], None]] = None

    def _ensure_client(self):
        if not config.GEMINI_API_KEY:
            raise ValueError("Gemini API key is missing (Settings → AI)")
        if self.client is None or self._key != config.GEMINI_API_KEY:
            self.client = genai.Client(api_key=config.GEMINI_API_KEY)
            self._key = config.GEMINI_API_KEY

    def _generate(self, contents, use_tools: bool):
        self._ensure_client()
        now = datetime.now().strftime("%A %d %B %Y, %H:%M")
        gen_config = types.GenerateContentConfig(
            system_instruction=f"{config.SYSTEM_PROMPT}\nCurrent date and time: {now}",
            tools=[_build_tools()] if use_tools else None,
        )
        for attempt in range(3):
            try:
                return self.client.models.generate_content(
                    model=config.LLM_MODEL, contents=contents, config=gen_config
                )
            except Exception as e:
                transient = getattr(e, "code", None) in (429, 500, 503, 504)
                if not transient or attempt == 2:
                    raise
                time.sleep(1.5 * (attempt + 1))

    def chat(self, user_message: str, use_tools: bool = True) -> str:
        """Send a message to Gemini and return the reply text.

        Raises RuntimeError if the API call fails.
        """
        user_content = types.Content(
            role="user", parts=[types.Part.from_text(text=user_message)]
        )
        history = self.conversation_history[-2 * config.HISTORY_TURNS:]
        contents = history + [user_content]
        last_tool_result = None

        try:
            response = self._generate(contents, use_tools)

            # Handle one or more (possibly parallel) tool calls, a few rounds at most
            for _ in range(config.MAX_TOOL_ROUNDS):
                calls = response.function_calls or []
                if not calls:
                    break

                contents.append(response.candidates[0].content)
                result_parts = []
                for call in calls:
                    args = dict(call.args) if call.args else {}
                    print(f"🔧 Calling tool: {call.name}({args})")
                    result = execute_tool(call.name, args)
                    print(f"✅ Tool result: {result}")
                    last_tool_result = result
                    if self.on_tool:
                        self.on_tool(call.name, args, result)
                    result_parts.append(types.Part.from_function_response(
                        name=call.name, response={"result": result}
                    ))
                contents.append(types.Content(role="user", parts=result_parts))
                response = self._generate(contents, use_tools)

            text = ""
            if response.candidates and not response.function_calls:
                text = (response.text or "").strip()
        except Exception as e:
            raise RuntimeError(f"LLM error: {e}") from e

        if not text:
            text = last_tool_result or "I'm not sure how to respond to that."

        self.conversation_history.append(user_content)
        self.conversation_history.append(
            types.Content(role="model", parts=[types.Part.from_text(text=text)])
        )
        return text

    def reset_conversation(self):
        """Clear conversation history."""
        self.conversation_history = []
        print("🔄 Conversation history cleared")
