# Foundry Agent Insights + Agent Optimizer demo

Three small agents and a few scripts that showcase two Microsoft Foundry features on an **existing** Foundry
project. No infrastructure is created; only agents (and their versions), one dataset, insight monitors and
optimization jobs.

| Feature | What it does | Demo agent |
| --- | --- | --- |
| [Agent Insights](https://learn.microsoft.com/azure/foundry/observability/how-to/agent-insights) | Reads production traces and surfaces recurring problems (hallucinations, tool failures, token spikes, security) with evidence and a proposed fix | `travel-insights-demo` – prompt agent with 3 versions (flawed → fixed) |
| [Agent Optimizer](https://learn.microsoft.com/azure/foundry/agents/concepts/agent-optimizer-overview) – prompt agents | Portal wizard that rewrites instructions / tool descriptions / picks a model, scores candidates on a dataset, promotes the winner to a new version | `itinerary-optimize-demo` – prompt agent with a one-line prompt |
| Agent Optimizer – hosted agents | `azd ai agent optimize` tunes the config your code loads (`instructions.md`, `skills/`, `tools.json`, model) | `travel-hosted-optimize-demo` – Python hosted agent, code deploy |

All tools use free public data: [Open-Meteo](https://open-meteo.com) (weather), [Nager.Date](https://date.nager.at)
(public holidays) and [Frankfurter](https://frankfurter.dev) (ECB exchange rates). Conversations and eval tasks
are synthetic.

**Start here:** [docs/concepts.md](docs/concepts.md) (primer) → [docs/insights-vs-evaluation-vs-optimizer.md](docs/insights-vs-evaluation-vs-optimizer.md) (when to use what, with a worked example) → [docs/demo-flow.md](docs/demo-flow.md) (step-by-step demo).

## Quick start

```powershell
az login; azd auth login
azd extension upgrade azure.ai.agents          # 1.3.1+ for `azd ai agent optimize`
python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python scripts\populate_env.py --subscription <sub-id> --account <foundry-account> --project <project>
.venv\Scripts\python scripts\grant_insights_rbac.py --include-me

.venv\Scripts\python agents\travel-insights\deploy.py
.venv\Scripts\python agents\itinerary-optimize\deploy.py
.venv\Scripts\python agents\travel-hosted-optimize\deploy.py

.venv\Scripts\python scripts\generate_traffic.py --agent travel-insights-demo --versions 1 2 3 --conversations 60 --scenarios data\travel_scenarios.jsonl --tools agents\travel-insights\tools.py
.venv\Scripts\python scripts\run_insights.py
.venv\Scripts\python scripts\create_rubric_evaluators.py
.venv\Scripts\python agents\travel-hosted-optimize\optimize.py --no-wait
```

Then follow [docs/demo-flow.md](docs/demo-flow.md) for the portal walkthrough.

## Repository layout

```text
.env.example                     settings (copy to .env or run scripts/populate_env.py)
common/foundry.py                .env loading, Azure CLI credential, project client
scripts/
  populate_env.py                fill .env from an existing project (read-only)
  grant_insights_rbac.py         role assignments Insights needs (idempotent)
  generate_traffic.py            synthetic conversations → traces (prompt or --hosted agents)
  run_insights.py                create/reuse the insight monitor, run a scan, print insights
  create_rubric_evaluators.py    register the rubric evaluators the optimizer demos score with
data/                            synthetic conversation scenarios
agents/
  travel-insights/               Insights demo: instructions/v1-v3.md, client-side tools, deploy.py
  itinerary-optimize/            prompt-optimizer demo: v1 prompt, eval dataset, deploy.py
  travel-hosted-optimize/        hosted-optimizer demo: optimizer-ready Python agent, eval dataset,
                                 deploy.py (azd code deploy), optimize.py (azd ai agent optimize)
docs/                            concepts primer, Insights vs Evaluation vs Optimizer, demo flow
```

## Requirements

* An existing Foundry project in an Insights-supported region with Application Insights connected.
* Model deployments: a chat model for the agents and evaluation (e.g. `gpt-4.1-mini`) and a GPT-5+ model for
  the Insights judge and optimizer (e.g. `gpt-5.4`).
* Roles: Foundry User (prompt agents) / Foundry Project Manager (hosted agents) on the project; the Insights
  identity roles are handled by `scripts/grant_insights_rbac.py`.
* Hosted-agent optimization requires the subscription to be enabled for Agent Optimizer.
* Python 3.10+, Azure CLI, Azure Developer CLI 1.37+.
