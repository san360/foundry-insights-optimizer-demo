"""Trip budget advisor - an optimizer-ready Foundry hosted agent (Responses protocol, code deploy).

Optimizer integration (the only optimizer-specific code):
  * load_config() returns the baseline from .agent_configs/baseline/ (instructions.md, tools.json,
    skills/) or, during an optimization run, the candidate configuration.
  * The model, instructions, skill bodies and tool descriptions all come from that config.

Tools call free public APIs (Open-Meteo, Nager.Date, Frankfurter) and are executed inside the container.
"""

import asyncio
import json
import logging
import os
from pathlib import Path

from azure.ai.agentserver.optimization import OptimizationConfig, load_config, load_skills_from_dir
from azure.ai.agentserver.responses import (
    CreateResponse,
    ResponseContext,
    ResponseEventStream,
    ResponsesAgentServerHost,
    ResponsesServerOptions,
)
from azure.ai.agentserver.responses.models import (
    ResponseUsage,
    ResponseUsageInputTokensDetails,
    ResponseUsageOutputTokensDetails,
)
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

from travel_tools import IMPLEMENTATIONS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("travel-hosted-optimize")

MAX_TOOL_ROUNDS = 6

# ── Optimizer-ready configuration ────────────────────────────────────────────
config = load_config() or OptimizationConfig(instructions="You are a travel assistant.", source="defaults")
if not config.skills and config.skills_dir:
    config.skills.extend(load_skills_from_dir(Path(config.skills_dir)))

MODEL = config.model or os.getenv("AZURE_AI_MODEL_DEPLOYMENT_NAME", "gpt-4-1-mini")


def build_instructions(cfg: OptimizationConfig) -> str:
    text = cfg.compose_instructions()
    bodies = [f"### Skill: {s.name}\n{s.body.strip()}" for s in cfg.skills if s.body]
    return text + ("\n\n## Skill details\n" + "\n\n".join(bodies) if bodies else "")


def responses_tools(cfg: OptimizationConfig) -> list[dict]:
    """tools.json uses the chat-completions shape; the Responses API wants it flattened."""
    tools = []
    for item in cfg.tool_definitions or []:
        fn = item.get("function", item)
        tools.append({"type": "function", "name": fn["name"], "description": fn.get("description", ""),
                      "parameters": fn.get("parameters", {"type": "object", "properties": {}})})
    return tools


INSTRUCTIONS = build_instructions(config)
TOOLS = responses_tools(config)
logger.info("Config source=%s | model=%s | prompt_len=%d | skills=%d | tools=%d",
            config.source, MODEL, len(INSTRUCTIONS), len(config.skills), len(TOOLS))

# ── Foundry client ───────────────────────────────────────────────────────────
_endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT") or os.environ.get("AZURE_AI_PROJECT_ENDPOINT")
if not _endpoint:
    raise EnvironmentError("FOUNDRY_PROJECT_ENDPOINT must be set (it is injected automatically when hosted).")
_responses = AIProjectClient(endpoint=_endpoint, credential=DefaultAzureCredential()).get_openai_client().responses


def _history_to_input(history: list, current: str) -> list[dict]:
    items = []
    for item in history:
        for content in item.get("content") or []:
            text = content.get("text")
            if content.get("type") == "output_text" and text:
                items.append({"role": "assistant", "content": text})
            elif content.get("type") == "input_text" and text:
                items.append({"role": "user", "content": text})
    items.append({"role": "user", "content": current})
    return items


def run_model(input_items: list[dict]):
    """Call the model and execute tool calls until it produces a final answer."""
    totals = {"input": 0, "output": 0}
    response = None
    for _ in range(MAX_TOOL_ROUNDS):
        response = _responses.create(model=MODEL, instructions=INSTRUCTIONS, input=input_items,
                                     tools=TOOLS or None, store=False)
        if response.usage:
            totals["input"] += response.usage.input_tokens or 0
            totals["output"] += response.usage.output_tokens or 0
        calls = [o for o in response.output if o.type == "function_call"]
        if not calls:
            break
        for call in calls:
            input_items.append({"type": "function_call", "call_id": call.call_id,
                                "name": call.name, "arguments": call.arguments})
            try:
                result = IMPLEMENTATIONS[call.name](**json.loads(call.arguments or "{}"))
            except Exception as exc:
                result = {"error": f"{type(exc).__name__}: {exc}"}
            input_items.append({"type": "function_call_output", "call_id": call.call_id, "output": json.dumps(result)})
    return response, totals


# ── Agent server ─────────────────────────────────────────────────────────────
app = ResponsesAgentServerHost(options=ResponsesServerOptions(default_fetch_history_count=20))


@app.response_handler
async def handler(request: CreateResponse, context: ResponseContext, _cancel: asyncio.Event):
    user_input = await context.get_input_text() or "Hello!"
    history = await context.get_history()
    response, totals = await asyncio.get_running_loop().run_in_executor(
        None, lambda: run_model(_history_to_input(history, user_input)))
    text = (response.output_text if response else "") or "Sorry, I could not complete that request."

    usage = ResponseUsage(
        input_tokens=totals["input"], output_tokens=totals["output"], total_tokens=totals["input"] + totals["output"],
        input_tokens_details=ResponseUsageInputTokensDetails(cached_tokens=0),
        output_tokens_details=ResponseUsageOutputTokensDetails(reasoning_tokens=0),
    )
    stream = ResponseEventStream(response_id=context.response_id, request=request)

    async def events():
        yield stream.emit_created()
        yield stream.emit_in_progress()
        message = stream.add_output_item_message()
        yield message.emit_added()
        content = message.add_text_content()
        yield content.emit_added()
        yield content.emit_delta(text)
        yield content.emit_text_done(text)
        yield content.emit_done()
        yield message.emit_done()
        yield stream.emit_completed(usage=usage)

    return events()


app.run()
