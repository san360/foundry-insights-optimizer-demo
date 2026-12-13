"""Start an Agent Optimizer run for the hosted agent (wraps `azd ai agent optimize`).

The optimizer evaluates the deployed baseline on evals/travel-hosted-eval.jsonl with the rubric evaluator
`travel-budget-rubric` (created once by `azd ai eval generate`, see docs/demo-flow.md), generates candidates
(instructions.md, skills/, tools.json descriptions, optional model choice), scores them and ranks them.

Usage:
  python agents/travel-hosted-optimize/optimize.py                # submit and stream progress
  python agents/travel-hosted-optimize/optimize.py --no-wait      # submit and return the job id
Then follow docs/demo-flow.md: review in the portal, `azd ai agent optimize apply --candidate <id>`, `azd deploy`.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from common.foundry import env  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--max-candidates", type=int, default=3)
    p.add_argument("--no-wait", action="store_true")
    a = p.parse_args()
    cmd = [shutil.which("azd") or "azd", "ai", "agent", "optimize",
           "--dataset", "evals/travel-hosted-eval.jsonl",
           "--evaluator", "travel-budget-rubric",
           "--eval-model", env("EVAL_MODEL_DEPLOYMENT"),
           "--optimize-model", env("OPTIMIZATION_MODEL_DEPLOYMENT"),
           "--max-candidates", str(a.max_candidates),
           "--no-prompt", "-e", "demo"]
    if a.no_wait:
        cmd.append("--no-wait")
    print(">", " ".join(cmd))
    subprocess.run(cmd, cwd=HERE, check=True, env=os.environ)


if __name__ == "__main__":
    main()
