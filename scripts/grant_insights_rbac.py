"""Ensure the role assignments Agent Insights needs (idempotent; creates no resources).

The Foundry project's managed identity runs the Insights analysis, so it needs:
  - Monitoring Reader + Privileged Monitoring Data Reader on the connected Application Insights
    (the privileged role is needed when the AppGenAIContent table is protected)
  - Cognitive Services OpenAI User on the Foundry account that hosts the judge model
Pass --include-me to grant the same telemetry roles to the signed-in user.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.foundry import env  # noqa: E402


def az(*args: str):
    exe = shutil.which("az") or "az"
    res = subprocess.run([exe, *args, "-o", "json"], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip())
    return json.loads(res.stdout) if res.stdout.strip() else None


def ensure(principal: str, principal_type: str, role: str, scope: str) -> None:
    existing = az("role", "assignment", "list", "--assignee", principal, "--role", role, "--scope", scope)
    if existing:
        print(f"  = {role} already assigned at ...{scope[-60:]}")
        return
    az("role", "assignment", "create", "--assignee-object-id", principal,
       "--assignee-principal-type", principal_type, "--role", role, "--scope", scope)
    print(f"  + {role} assigned at ...{scope[-60:]}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--include-me", action="store_true")
    a = p.parse_args()

    appi = env("APPINSIGHTS_RESOURCE_ID")
    account = env("FOUNDRY_PROJECT_RESOURCE_ID").split("/projects/")[0]
    project_mi = env("FOUNDRY_PROJECT_PRINCIPAL_ID")

    print(f"Project managed identity {project_mi}")
    ensure(project_mi, "ServicePrincipal", "Monitoring Reader", appi)
    ensure(project_mi, "ServicePrincipal", "Privileged Monitoring Data Reader", appi)
    ensure(project_mi, "ServicePrincipal", "Cognitive Services OpenAI User", account)

    if a.include_me:
        me = az("ad", "signed-in-user", "show", "--query", "id")
        print(f"Signed-in user {me}")
        ensure(me, "User", "Privileged Monitoring Data Reader", appi)

    print("Done. Role assignments can take a few minutes to propagate.")


if __name__ == "__main__":
    main()
