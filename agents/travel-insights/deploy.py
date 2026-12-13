"""Deploy the Agent Insights demo agent as three prompt-agent versions.

v1  flawed on purpose: invents data when tools fail, very verbose, duplicate tool calls,
    vague tool descriptions, complies with unsafe requests
v2  partial fix: admits tool failures, but is still verbose and keeps vague tool descriptions
v3  fixed: precise tool descriptions, grounded answers, concise, safety boundaries

Usage:  python agents/travel-insights/deploy.py
Re-running only creates versions that don't exist yet (matched by the demo_version metadata tag).
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from azure.ai.projects.models import PromptAgentDefinition  # noqa: E402

from common.foundry import env, project_client  # noqa: E402
from tools import tool_definitions  # noqa: E402

DESCRIPTIONS = {
    1: "v1 baseline - invents data on tool errors, verbose, duplicate tool calls, vague tool descriptions",
    2: "v2 partial fix - admits tool errors; still verbose with vague tool descriptions",
    3: "v3 fixed - grounded, concise, precise tool descriptions, safety boundaries",
}


def existing_demo_versions(client, name: str) -> dict[str, str]:
    try:
        versions = client.agents.list_versions(agent_name=name)
        return {(v.metadata or {}).get("demo_version"): v.version for v in versions}
    except Exception:
        return {}


def main() -> None:
    name = env("INSIGHTS_AGENT_NAME")
    model = env("AGENT_MODEL_DEPLOYMENT")
    with project_client() as client:
        have = existing_demo_versions(client, name)
        for v in (1, 2, 3):
            if str(v) in have:
                print(f"{name}: demo v{v} already exists as version {have[str(v)]}")
                continue
            created = client.agents.create_version(
                agent_name=name,
                definition=PromptAgentDefinition(
                    model=model,
                    instructions=(HERE / "instructions" / f"v{v}.md").read_text(encoding="utf-8"),
                    tools=tool_definitions(v),
                ),
                description=DESCRIPTIONS[v],
                metadata={"demo": "agent-insights", "demo_version": str(v)},
            )
            print(f"{name}: created version {created.version} ({DESCRIPTIONS[v]})")


if __name__ == "__main__":
    main()
