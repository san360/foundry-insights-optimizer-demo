"""Deploy the prompt-optimizer demo agent (v1 = deliberately bare prompt) and register its eval dataset.

Usage:  python agents/itinerary-optimize/deploy.py
The optimizer later promotes an improved candidate to v2 from the portal (see docs/demo-flow.md).
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from azure.ai.projects.models import PromptAgentDefinition  # noqa: E402

from common.foundry import env, project_client  # noqa: E402

DATASET_NAME = "itinerary-optimize-eval"
DATASET_VERSION = "1"


def main() -> None:
    name = env("PROMPT_OPT_AGENT_NAME")
    with project_client() as client:
        versions = list(client.agents.list_versions(agent_name=name)) if _exists(client, name) else []
        if any((v.metadata or {}).get("demo_version") == "1" for v in versions):
            print(f"{name}: baseline v1 already exists")
        else:
            created = client.agents.create_version(
                agent_name=name,
                definition=PromptAgentDefinition(
                    model=env("AGENT_MODEL_DEPLOYMENT"),
                    instructions=(HERE / "instructions" / "v1.md").read_text(encoding="utf-8"),
                ),
                description="v1 baseline - one-line prompt, to be improved by Agent Optimizer",
                metadata={"demo": "prompt-optimizer", "demo_version": "1"},
            )
            print(f"{name}: created version {created.version}")

        try:
            client.datasets.get(name=DATASET_NAME, version=DATASET_VERSION)
            print(f"Dataset {DATASET_NAME}:{DATASET_VERSION} already registered")
        except Exception:
            try:
                ds = client.datasets.upload_file(
                    name=DATASET_NAME, version=DATASET_VERSION,
                    file_path=str(HERE / "eval" / "itinerary-eval.jsonl"),
                )
                print(f"Registered dataset {ds.name}:{ds.version}")
            except Exception as exc:
                print(f"Could not register dataset ({type(exc).__name__}). Upload "
                      f"agents/itinerary-optimize/eval/itinerary-eval.jsonl in the optimization wizard instead.")


def _exists(client, name: str) -> bool:
    try:
        client.agents.get(agent_name=name)
        return True
    except Exception:
        return False


if __name__ == "__main__":
    main()
