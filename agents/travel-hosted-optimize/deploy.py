"""Deploy the optimizer-ready hosted agent with the Azure Developer CLI (code deploy, no container registry).

On first run this generates azure.yaml + an azd environment that point at the EXISTING project from the
root .env (`azd ai agent init --project-id ... --model-deployment ... --deploy-mode code`), then runs
`azd deploy`. Nothing is provisioned: the generated azure.yaml declares no model deployments and code
deploy uploads a ZIP that Foundry builds remotely.

Usage:  python agents/travel-hosted-optimize/deploy.py
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from common.foundry import env  # noqa: E402

SRC = "src/travel-hosted-optimize"
AZD_ENV = "demo"


def azd(*args: str) -> None:
    cmd = [shutil.which("azd") or "azd", *args]
    print(">", " ".join(cmd))
    subprocess.run(cmd, cwd=HERE, check=True, env=os.environ)


def main() -> None:
    if not (HERE / "azure.yaml").exists():
        azd("ai", "agent", "init", "--src", SRC,
            "--project-id", env("FOUNDRY_PROJECT_RESOURCE_ID"),
            "--model-deployment", env("AGENT_MODEL_DEPLOYMENT"),
            "--deploy-mode", "code", "--runtime", "python_3_13", "--entry-point", "main.py",
            "--agent-name", env("HOSTED_OPT_AGENT_NAME"), "--protocol", "responses",
            "--no-prompt", "-e", AZD_ENV)
        # Tell load_config() where the baseline/candidate configs live inside the deployed package.
        manifest = HERE / "azure.yaml"
        text = manifest.read_text(encoding="utf-8")
        marker = "AZURE_AI_MODEL_DEPLOYMENT_NAME: ${AZURE_AI_MODEL_DEPLOYMENT_NAME}"
        if "OPTIMIZATION_LOCAL_DIR" not in text and marker in text:
            indent = text.split(marker)[0].rsplit("\n", 1)[1]
            text = text.replace(marker, f"{marker}\n{indent}OPTIMIZATION_LOCAL_DIR: .agent_configs")
            manifest.write_text(text, encoding="utf-8")
    azd("deploy", "--no-prompt", "-e", AZD_ENV)
    azd("ai", "agent", "invoke", "How much is 200 EUR in USD?", "--no-prompt", "-e", AZD_ENV)


if __name__ == "__main__":
    main()
