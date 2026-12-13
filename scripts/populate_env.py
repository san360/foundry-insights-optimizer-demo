"""Populate .env by reading an EXISTING Foundry project with the Azure CLI.

Nothing is created. Example:
    python scripts/populate_env.py --subscription <sub-id> --account <foundry-account> --project <project-name>
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARM_API = "2025-06-01"


def az(*args: str):
    exe = shutil.which("az") or "az"
    out = subprocess.run([exe, *args, "-o", "json"], capture_output=True, text=True, check=True).stdout
    return json.loads(out) if out.strip() else None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--subscription", required=True)
    p.add_argument("--account", required=True, help="Foundry (AIServices) account name")
    p.add_argument("--project", required=True, help="Foundry project name")
    a = p.parse_args()

    accounts = az("resource", "list", "--subscription", a.subscription,
                  "--resource-type", "Microsoft.CognitiveServices/accounts", "--name", a.account)
    if not accounts:
        raise SystemExit(f"Foundry account {a.account} not found in subscription {a.subscription}")
    account_id = accounts[0]["id"]
    rg = accounts[0]["resourceGroup"]
    location = accounts[0]["location"]

    project_id = f"{account_id}/projects/{a.project}"
    project = az("rest", "--method", "get", "--url", f"https://management.azure.com{project_id}?api-version={ARM_API}")
    endpoint = project["properties"]["endpoints"]["AI Foundry API"]

    connections = az("rest", "--method", "get",
                     "--url", f"https://management.azure.com{project_id}/connections?api-version={ARM_API}")
    appi_id = next((c["properties"]["target"] for c in connections.get("value", [])
                    if c["properties"].get("category") == "AppInsights"), "")
    appi_cs = ""
    if appi_id:
        appi_cs = az("resource", "show", "--ids", appi_id, "--query", "properties.ConnectionString") or ""

    tenant = az("account", "show", "--subscription", a.subscription, "--query", "tenantId")

    values = {
        "AZURE_SUBSCRIPTION_ID": a.subscription,
        "AZURE_TENANT_ID": tenant,
        "AZURE_RESOURCE_GROUP": rg,
        "AZURE_LOCATION": location,
        "FOUNDRY_ACCOUNT_NAME": a.account,
        "FOUNDRY_PROJECT_NAME": a.project,
        "FOUNDRY_PROJECT_ENDPOINT": endpoint,
        "FOUNDRY_PROJECT_RESOURCE_ID": project_id,
        "FOUNDRY_PROJECT_PRINCIPAL_ID": project.get("identity", {}).get("principalId", ""),
        "APPINSIGHTS_RESOURCE_ID": appi_id,
        "APPLICATIONINSIGHTS_CONNECTION_STRING": appi_cs,
    }

    env_path = REPO_ROOT / ".env"
    template = env_path if env_path.exists() else REPO_ROOT / ".env.example"
    lines = template.read_text(encoding="utf-8").splitlines()
    seen = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in values and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={values[key]}"
            seen.add(key)
    lines += [f"{k}={v}" for k, v in values.items() if k not in seen]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {env_path}")
    for k, v in values.items():
        shown = v if "CONNECTION_STRING" not in k else (v[:30] + "..." if v else "")
        print(f"  {k}={shown}")
    if not appi_id:
        print("WARNING: no Application Insights connection found on the project; Insights needs one.")


if __name__ == "__main__":
    main()
