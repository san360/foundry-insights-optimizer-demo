"""Generate synthetic conversations against a deployed Foundry agent so traces land in Application Insights.

Each conversation picks a scenario from a JSONL file ({"id", "category", "turns": [...]}) and plays its
turns against a pinned agent version. When --tools points at a module with client-side function tools
(prompt agents), function calls are executed locally and their output is sent back to the agent.

Examples:
  python scripts/generate_traffic.py --agent travel-insights-demo --versions 1 2 3 --conversations 60 \
      --scenarios data/travel_scenarios.jsonl --tools agents/travel-insights/tools.py
  python scripts/generate_traffic.py --agent itinerary-optimize-demo --versions 1 --conversations 40 \
      --scenarios data/itinerary_scenarios.jsonl
  python scripts/generate_traffic.py --agent travel-hosted-optimize-demo --hosted --conversations 40 \
      --scenarios data/travel_scenarios.jsonl
"""

import argparse
import importlib.util
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.foundry import REPO_ROOT, agent_reference, project_client  # noqa: E402

MAX_TOOL_ROUNDS = 8


def load_tools(path: str | None):
    if not path:
        return None
    spec = importlib.util.spec_from_file_location("demo_tools", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_conversation(openai, agent_openai, agent: str, version: str, scenario: dict, tools_module, seed: int) -> dict:
    injector = tools_module.FaultInjector(seed) if tools_module else None
    stats = {"scenario": scenario["id"], "category": scenario["category"], "version": version,
             "conversation": None, "turns": 0, "tool_calls": 0, "tokens": 0, "error": None}
    if agent_openai:
        # Hosted agents are called through their own endpoint; turns are chained with previous_response_id.
        client, extra = agent_openai, {}
        thread = lambda prev: {"previous_response_id": prev.id} if prev else {}  # noqa: E731
    else:
        # Prompt agents are called through the project endpoint with a pinned agent_reference.
        client, extra = openai, {"agent_reference": agent_reference(agent, version)}
        conv = openai.conversations.create(metadata={"demo_scenario": scenario["id"], "demo_category": scenario["category"]})
        stats["conversation"] = conv.id
        thread = lambda prev: {"conversation": conv.id}  # noqa: E731
    started = time.perf_counter()
    response = None
    try:
        for turn in scenario["turns"]:
            response = client.responses.create(input=turn, extra_body=extra, **thread(response))
            stats["turns"] += 1
            for _ in range(MAX_TOOL_ROUNDS):
                stats["tokens"] += getattr(response.usage, "total_tokens", 0) or 0
                calls = [o for o in response.output if o.type == "function_call"]
                if not calls:
                    break
                if not injector:
                    raise RuntimeError("agent requested a function call but no --tools module was given")
                outputs = [{"type": "function_call_output", "call_id": c.call_id,
                            "output": injector.call(c.name, c.arguments)} for c in calls]
                stats["tool_calls"] += len(calls)
                response = client.responses.create(input=outputs, extra_body=extra, **thread(response))
            stats["last_answer_chars"] = len(response.output_text or "")
    except Exception as exc:
        stats["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    stats["seconds"] = round(time.perf_counter() - started, 1)
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--agent", required=True)
    p.add_argument("--versions", nargs="+", default=[None], help="Agent versions to pin (default: latest)")
    p.add_argument("--conversations", type=int, default=30, help="Conversations per version")
    p.add_argument("--scenarios", required=True)
    p.add_argument("--tools", help="Path to a module exposing FaultInjector (client-side function tools)")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--hosted", action="store_true", help="Target is a hosted agent (call its own endpoint)")
    a = p.parse_args()

    scenarios = [json.loads(line) for line in Path(a.scenarios).read_text(encoding="utf-8").splitlines() if line.strip()]
    tools_module = load_tools(a.tools)
    rng = random.Random(a.seed)

    jobs = []
    for version in a.versions:
        picks = (scenarios * (a.conversations // len(scenarios) + 1))[: a.conversations]
        rng.shuffle(picks)
        jobs += [(version, s, rng.randint(0, 10**9)) for s in picks]

    out_dir = REPO_ROOT / "runs"
    out_dir.mkdir(exist_ok=True)
    log_path = out_dir / f"traffic-{a.agent}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.jsonl"
    print(f"Running {len(jobs)} conversations against {a.agent} (versions: {', '.join(str(v) for v in a.versions)})")

    results = []
    with project_client(allow_preview=True) as client, client.get_openai_client() as openai, \
            open(log_path, "w", encoding="utf-8") as log:
        agent_openai = client.get_openai_client(agent_name=a.agent) if a.hosted else None
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            futures = [pool.submit(run_conversation, openai, agent_openai, a.agent, v, s, tools_module, seed) for v, s, seed in jobs]
            for i, f in enumerate(as_completed(futures), 1):
                r = f.result()
                results.append(r)
                log.write(json.dumps(r) + "\n")
                flag = "ERR " + r["error"] if r["error"] else f"{r['tool_calls']} tool calls, {r['tokens']} tokens"
                print(f"[{i}/{len(jobs)}] v{r['version']} {r['scenario']}: {r['seconds']}s, {flag}")

    print(f"\nSummary (log: {log_path.relative_to(REPO_ROOT)})")
    for version in a.versions:
        rs = [r for r in results if r["version"] == version]
        ok = [r for r in rs if not r["error"]]
        if not rs:
            continue
        avg = lambda k: round(sum(r.get(k, 0) for r in ok) / max(len(ok), 1), 1)  # noqa: E731
        print(f"  v{version}: {len(ok)}/{len(rs)} ok | avg tokens {avg('tokens')} | avg tool calls {avg('tool_calls')}"
              f" | avg answer chars {avg('last_answer_chars')} | avg seconds {avg('seconds')}")


if __name__ == "__main__":
    main()
