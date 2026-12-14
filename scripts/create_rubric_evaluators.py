"""Create the rubric evaluators used by the optimizer demos (wraps `azd ai eval generate --evaluator`).

A rubric evaluator is a weighted list of quality dimensions generated from a short behaviour spec
(agents/*/eval*/agent-spec.md). It is registered in the Foundry project, so it can be selected in the
portal optimization wizard (prompt agent) and passed to `azd ai agent optimize --evaluator` (hosted agent).

Why: the built-in task_adherence evaluator checks adherence to the agent's OWN instructions, which a bare
baseline prompt satisfies trivially (baseline score 1.0 = nothing to optimize). A rubric scores the
behaviour you actually want.

Usage:  python scripts/create_rubric_evaluators.py
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.foundry import REPO_ROOT, env  # noqa: E402

RUBRICS = [
    # (agent env var, evaluator name, working dir, spec file, eval config dir)
    ("PROMPT_OPT_AGENT_NAME", "itinerary-rubric", "agents/itinerary-optimize", "eval/agent-spec.md", "eval"),
    ("HOSTED_OPT_AGENT_NAME", "travel-budget-rubric", "agents/travel-hosted-optimize", "evals/agent-spec.md", "evals"),
]


def main() -> None:
    for agent_var, name, cwd, spec, path in RUBRICS:
        cmd = [shutil.which("azd") or "azd", "ai", "eval", "generate", "--evaluator",
               "--target", env(agent_var), "--evaluator-name", name,
               "--generation-model", env("OPTIMIZATION_MODEL_DEPLOYMENT"),
               "--agent-instruction-file", spec, "--trace-days", "0", "--path", path, "--force",
               "--project-endpoint", env("FOUNDRY_PROJECT_ENDPOINT"), "--no-prompt"]
        print(">", " ".join(cmd))
        subprocess.run(cmd, cwd=REPO_ROOT / cwd, check=True, env=os.environ)


if __name__ == "__main__":
    main()
