"""Shared helpers: load .env, authenticate, and create Foundry clients."""

import os
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.identity import AzureCliCredential
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if not value:
        raise SystemExit(f"Missing required setting {name}. Run scripts/populate_env.py or edit .env.")
    return value


def credential() -> AzureCliCredential:
    # Uses your `az login` session. AZURE_TENANT_ID pins the tenant that owns the project.
    return AzureCliCredential(tenant_id=os.getenv("AZURE_TENANT_ID"), process_timeout=120)


def project_client(**kwargs) -> AIProjectClient:
    return AIProjectClient(endpoint=env("FOUNDRY_PROJECT_ENDPOINT"), credential=credential(), **kwargs)


def agent_reference(name: str, version: str | None = None) -> dict:
    ref = {"type": "agent_reference", "name": name}
    if version:
        ref["version"] = str(version)
    return ref
