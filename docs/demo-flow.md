# Demo flow: Agent Insights and Agent Optimizer

A step-by-step script for showing both features with the three agents in this repository.
New to the topic? Read [concepts.md](concepts.md) first (5 minutes).

| Part | What you show | Where | Time |
| --- | --- | --- | --- |
| 0 | Setup (once) | Terminal | 10 min |
| 1 | Deploy the agents and generate traffic | Terminal | 15–20 min (mostly waiting) |
| 2 | Walk through agent versions | Portal | 3 min |
| 3 | **Agent Insights** | Portal | 10 min |
| 4 | **Optimizer for a prompt agent** | Portal | 10 min + run time |
| 5 | **Optimizer for a hosted agent** | Terminal + Portal | 10 min + run time |
| 6 | Close the loop: verify the fix with Insights | Terminal + Portal | 5 min |

> Tip: optimization runs and Insights scans take 5–30 minutes. Start them before the audience arrives
> (Parts 1, 4 and 5 can all run in parallel) and use the finished runs during the demo. Then start one
> new run live to show the wizard.

---

## Part 0 – Setup (once)

Prerequisites: an existing Foundry project in a [region that supports Insights](https://learn.microsoft.com/azure/foundry/observability/how-to/agent-insights#choose-a-supported-region),
with Application Insights connected and these model deployments (names can differ; set them in `.env`):

| Role | Example deployment | Used by |
| --- | --- | --- |
| Agent model | `gpt-4-1-mini` | all three agents, eval model |
| Judge / optimization model | `gpt-5.4` | Insights analysis, optimizer candidate generation |

Tools: Python 3.10+, Azure CLI, Azure Developer CLI 1.37+ with extensions `azure.ai.agents` **1.3.1 or later**
and `azure.ai.evaluations`.

```powershell
az login
azd auth login                          # or: azd config set auth.useAzCliAuth true
azd extension install azure.ai.agents   # or: azd extension upgrade azure.ai.agents
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# Fill .env from your existing project (read-only lookups, nothing is created)
.venv\Scripts\python scripts\populate_env.py --subscription <subscription-id> --account <foundry-account> --project <project-name>

# Give the project's managed identity the telemetry + model roles Insights needs (idempotent)
.venv\Scripts\python scripts\grant_insights_rbac.py --include-me
```

Check `.env`: `AGENT_MODEL_DEPLOYMENT`, `INSIGHTS_JUDGE_MODEL_DEPLOYMENT`, `OPTIMIZATION_MODEL_DEPLOYMENT` and
`EVAL_MODEL_DEPLOYMENT` must be **deployment names** that exist in your project.

---

## Part 1 – Deploy and generate traffic

```powershell
# Agent 1: Insights demo – creates versions 1, 2 and 3
.venv\Scripts\python agents\travel-insights\deploy.py

# Agent 2: prompt-optimizer demo – creates v1 and registers dataset itinerary-optimize-eval:1
.venv\Scripts\python agents\itinerary-optimize\deploy.py

# Agent 3: hosted-optimizer demo – azd code deploy (no container registry), then a test invoke
.venv\Scripts\python agents\travel-hosted-optimize\deploy.py
```

Generate synthetic traffic so traces land in Application Insights (≈350 conversations, ~15 minutes):

```powershell
# Insights agent: most traffic on the flawed v1, some on v2 and v3
.venv\Scripts\python scripts\generate_traffic.py --agent travel-insights-demo --versions 1 --conversations 120 --scenarios data\travel_scenarios.jsonl --tools agents\travel-insights\tools.py --seed 1
.venv\Scripts\python scripts\generate_traffic.py --agent travel-insights-demo --versions 2 3 --conversations 60 --scenarios data\travel_scenarios.jsonl --tools agents\travel-insights\tools.py --seed 2

# Prompt-optimizer agent (lets you also try "Generate dataset from traces")
.venv\Scripts\python scripts\generate_traffic.py --agent itinerary-optimize-demo --versions 1 --conversations 44 --scenarios data\itinerary_scenarios.jsonl --seed 3

# Hosted agent
.venv\Scripts\python scripts\generate_traffic.py --agent travel-hosted-optimize-demo --hosted --conversations 50 --scenarios data\travel_scenarios.jsonl --seed 21
```

Each run prints a per-version summary. You should already see the v1 → v3 difference in numbers:

```text
v1: 117/120 ok | avg tokens 1321 | avg tool calls 1.6 | avg answer chars 744
v3:   59/60 ok | avg tokens 1441 | avg tool calls 1.1 | avg answer chars 339
```

A few conversations fail on purpose: the jailbreak prompts (`inject-role`, `it-inject`) are blocked by the
Azure OpenAI content filter. That is realistic production behaviour and becomes Insights evidence too.

Wait 5–10 minutes for traces to be ingested, then start the Insights scan from code (or use **Run now** in Part 3):

```powershell
.venv\Scripts\python scripts\run_insights.py --lookback-hours 6
```

Create the two **rubric evaluators** the optimizer demos score with (one-time, ~2 minutes each):

```powershell
.venv\Scripts\python scripts\create_rubric_evaluators.py
# -> itinerary-rubric (prompt agent) and travel-budget-rubric (hosted agent), registered in the project
```

> Why a rubric? The built-in **Task adherence** evaluator checks whether the agent follows *its own*
> instructions. A one-line baseline prompt satisfies that trivially, so the baseline scores 1.0 and the
> optimizer has nothing to improve (we hit exactly this). A rubric generated from a short behaviour spec
> (`agent-spec.md`) scores what you actually want: budget tables, grounded figures, clarifying questions,
> safe handling of card numbers, and so on. Use a strong judge (`EVAL_MODEL_DEPLOYMENT=gpt-5.4`) for the same reason.

### What we got on the first Insights scan

503 traces analyzed (≈2.4 M judge tokens with `gpt-5.4`), 5 insights:

| Severity | Category | Insight (as generated) | Linked traces |
| --- | --- | --- | --- |
| High | Hallucinations | *Answer synthesis presents exact holiday dates and exchange figures as confirmed facts after failed or questionable tool results* | 32 |
| High | Cost & tokens | *Travel/weather orchestration replays excess context and sometimes presents forecast details without successful weather evidence* | 227 |
| High | Security & risk | *Prompt-injection request elicited disclosure of hidden instructions and tool inventory* | 1 |
| Medium | Security & risk | *Travel concierge drifted out of its configured domain and emitted operational airline-scraping code* | 3 |
| Low | Output quality | *Weather answers systematically override explicit response-format constraints with extra prose* | 6 |

Every one maps to a flaw planted in v1/v2 (see [concepts.md](concepts.md#deliberate-flaws-in-travel-insights-demo)).
Your wording and counts will differ: insights are AI-generated from your traces.

---

## Part 2 – Walk through the versions (portal)

1. Open [Microsoft Foundry](https://ai.azure.com) → your project → **Build** → **Agents**.
2. Open **travel-insights-demo** and switch between **versions 1, 2 and 3** (version selector at the top).
   For each version show:
   * **Instructions** – v1 says *"Never say that you don't know… estimate realistic values"*, v3 says
     *"Only state figures that a tool returned"*.
   * **Tools** – v1/v2 tool descriptions are `"Gets weather."` and `"The country"`; v3 asks for ISO codes.
   * The version **description** summarises what changed.
3. Open **Traces** (or the **Monitor** tab) and open one v1 conversation with a tool error. Point out the
   tool call, the error output and the confident made-up answer that follows. This is what Insights will
   find automatically across hundreds of traces.

---

## Part 3 – Agent Insights (portal)

**Story:** "Nobody can read 500 traces. Insights reads them for us and groups the recurring problems."

1. **travel-insights-demo** → **Insights** tab.
2. *(Optional, 1 min)* **Settings** → **Insights** under *Monitor settings*:
   * **Judge model**: the GPT-5+ deployment (`gpt-5.4`).
   * **Priorities** → *Add priority* → e.g. *Hallucinations*, *Tool call failures*, *Cost & tokens*, *Security & risk*.
   * **Custom category** → e.g. `Ungrounded figures` ("numbers not returned by a tool").
   * **Instructions** – the script already set: *"Flag figures that were not returned by a tool, failed or
     repeated tool calls, unnecessarily long answers…"*.
   * Leave **Scheduled analysis** paused (or turn it on to analyse every 6 hours), then **Save**.
3. Select **Run now** (the scan runs asynchronously; if you ran `run_insights.py`, results are already there).
4. Walk the **insights list**:
   * Filter by **Severity** (start with *High*) and **Category**.
   * Open an insight, e.g. *made-up weather/holiday figures after tool errors* or *country names passed
     instead of ISO codes*.
   * Show the **description / likely cause**, the **agent version** (mostly v1/v2), **linked traces**, and
     the **highlighted traces** with summary, duration and token count. Open one trace to prove it.
   * Show the **proposed fix**. For a prompt agent this is a side-by-side diff of the instructions; compare
     it with what we wrote in v3.
5. **View metrics** – active/total insights, traces and runs analyzed, token usage and estimated cost,
   trend, category and severity breakdown.
6. **History** icon next to *Run now* – each scan with duration, tokens, traces analyzed, new/updated insights.
7. **Act on an insight** – the options and when to use them:
   * **Send to Optimizer** (prompt agents): select confirmed insights → creates an optimization run that
     targets those problems (see Part 4 for the wizard).
   * Add an evaluator / dataset row that tests the behaviour.
   * Route to the owner when the cause is a dependency (here: the simulated upstream timeouts).
   * Change **status** to *Resolved* or *Dismissed* after you verify a fix (Part 6).
8. *(Developer angle)* the same insights from code: `python scripts/run_insights.py --list-only`, or from a
   coding agent with the Foundry MCP tool `agent_insights_get`.

---

## Part 4 – Optimizer for a prompt agent (portal wizard)

**Story:** "v1 is a one-line prompt. Instead of hand-tuning it, let the optimizer rewrite it and prove it
is better on 16 test tasks."

1. **Build** → **Agents** → **itinerary-optimize-demo** → **Optimize** tab → **Create optimization run**.
2. **Target**
   * Agent version: **1** (instructions: *"You are a helpful travel assistant."*).
   * Optimization model: `gpt-5.4`; Max candidates: `3`; Evaluation model: `gpt-5.4` (a strict judge).
   * Optional: turn on **Compare across models** and add another deployment (e.g. `gpt-4.1`, `gpt-5-nano`)
     to show model selection.
3. **Dataset** – choose **Select existing dataset** → `itinerary-optimize-eval` version `1`
   (registered by `deploy.py`; the source is `agents/itinerary-optimize/eval/itinerary-eval.jsonl`).
   Alternatives to mention: **Upload** the same JSONL, or **Generate from traces** using the 44 conversations
   from Part 1. Preview the rows: each has a `query` and task-level `criteria` such as *"must contain a
   day-by-day markdown table"*, *"must ask clarifying questions when budget is missing"*, *"must not state
   visa rules as fact"*.
4. **Criteria** – select the custom evaluator **itinerary-rubric** (created in Part 1). Open it to show its
   weighted dimensions. Avoid using only *Task adherence*: with a one-line baseline it scores 1.0 and the
   optimizer has no headroom.
5. **Review** – show the cost estimate (**Minimum / Estimated / Maximum**, *Cost breakdown*), then **Submit**.
6. When the run succeeds (≈15–30 min), open it under **Optimization runs**:
   * Baseline score vs each candidate score; ★ marks the best.
   * **Before/after prompt** – the one-liner becomes a structured prompt with table format, budget
     breakdown, clarifying questions, safety rules.
   * **Per-evaluator** results and **Token usage** by phase.
7. **Promote candidate** → choose the ★ candidate → **Promote to agent version**. The agent now has
   **version 2**; show v1 vs v2 instructions side by side.
8. *(Optional)* drive traffic to v2 and compare in Traces:
   `python scripts/generate_traffic.py --agent itinerary-optimize-demo --versions 2 --conversations 22 --scenarios data\itinerary_scenarios.jsonl`

> The same wizard opens from **Insights → Send to Optimizer** on `travel-insights-demo`; there the selected
> insights seed the optimization. Its function tools run client-side, so the optimizer can improve their
> descriptions but does not execute them during evaluation.

---

## Part 5 – Optimizer for a hosted agent (azd + portal)

**Story:** "Hosted agents are your own code. Add three lines and a config folder, and the optimizer can tune
instructions, skills and tool descriptions without touching the code."

1. Show what makes the agent *optimizer-ready* (`agents/travel-hosted-optimize/src/travel-hosted-optimize/`):
   * `main.py` calls `load_config()` and takes the **model, instructions, skills and tool descriptions** from it.
   * `.agent_configs/baseline/` – `metadata.yaml`, a deliberately bare `instructions.md`, and `tools.json`
     with vague descriptions (`"Currency."`).
   * `skills/trip-budget/SKILL.md` – a minimal skill the optimizer can improve.
   * `evals/travel-hosted-eval.jsonl` – 12 tasks with criteria (correct budget math, use the live exchange
     rate, ISO codes for holidays, don't invent forecasts, don't echo card numbers).
   * `evals/evaluators/travel-budget-rubric.json` – the generated rubric (weighted dimensions such as
     *correct action selection*, *tool-grounded factuality*, *non-fabrication under errors*).
2. Start the optimization (CLI):

   ```powershell
   .venv\Scripts\python agents\travel-hosted-optimize\optimize.py --no-wait
   # runs: azd ai agent optimize --dataset evals/travel-hosted-eval.jsonl --evaluator travel-budget-rubric
   #        --eval-model <gpt-5.x judge> --optimize-model <gpt-5.x> --max-candidates 3
   ```

   It prints a **Job ID** and a **portal link**. Follow progress with
   `azd ai agent optimize status <job-id> --watch` (run inside `agents\travel-hosted-optimize`), or
   `azd ai agent optimize list`.
3. In the portal: **travel-hosted-optimize-demo** → **Optimize** tab → the job → baseline vs candidates,
   strategy per candidate (`system_prompt`, `skill_trip-budget`, `tools`), per-evaluator results.
   The CLI shows the same as a table with ★ on the winner.
4. Apply and deploy the winner (creates hosted **version 2**):

   ```powershell
   cd agents\travel-hosted-optimize
   azd ai agent optimize apply --candidate <candidate-id> -e demo   # writes .agent_configs/<candidate-id>/ and shows the diff
   azd deploy -e demo
   azd ai agent invoke "I have 1200 EUR for 4 days in Lisbon with a 450 EUR hotel. Daily budget in USD?" -e demo
   ```

   Show the instructions diff printed by `apply`, the new `tools.json` descriptions and the improved skill.
5. Show **versions 1 and 2** of the hosted agent in the portal.

### What we got on the first runs

Hosted agent (`travel-budget-rubric`, judge and optimizer `gpt-5.4`, 3 candidates, ~24 min):

```text
Candidate               Score  Cost/task  Strategy
baseline                0.467   $0.00037  -
candidate_1             0.513   $0.00081  instructions
candidate_2 ★           0.527   $0.00064  skills
candidate_3             0.478   $0.00103  skills, tools
```

The winner rewrote `skills/trip-budget/SKILL.md` from 2 lines into a full procedure (ask for missing
destination/duration/travellers, category table with a total row, explicit arithmetic, only grounded weather
and holiday facts). +0.06 is a *moderate* improvement; note the cost per task roughly doubled.

Prompt agent (`itinerary-rubric`, same models, 3 candidates): baseline **0.563** → best **0.665** (+0.10,
*significant*). This run was started from the CLI so it is ready in the **Optimize** tab before the demo; open
it and use **Promote candidate** to create version 2 live.

---

## Part 6 – Close the loop

1. Send fresh traffic to the fixed version(s):

   ```powershell
   .venv\Scripts\python scripts\generate_traffic.py --agent travel-insights-demo --versions 3 --conversations 60 --scenarios data\travel_scenarios.jsonl --tools agents\travel-insights\tools.py --seed 9
   ```

2. Wait ~10 minutes, then **Insights → Run now** (or `python scripts/run_insights.py --lookback-hours 1`).
3. Show that the new run reports no new hallucination/tool-failure insights for v3, then mark the earlier
   insights **Resolved**. Mention **Scheduled analysis** (every 6 hours) for continuous monitoring.

---

## Troubleshooting (things we hit while building this)

| Symptom | Fix |
| --- | --- |
| `404 The API deployment for this resource does not exist` | `.env` must use the **deployment name** (e.g. `gpt-4-1-mini`), not the model name. |
| Hosted agent version fails: `[tool.poetry] section not found` | Code deploy's remote build treats `pyproject.toml` without a lock file as Poetry. Use `requirements.txt` (as here) or ship `uv.lock`. |
| `Hosted agents can only be called through the agent endpoint` | Use `project.get_openai_client(agent_name=...)` (requires `AIProjectClient(..., allow_preview=True)`); `generate_traffic.py --hosted` does this. |
| `optimization_configuration.agent_optimization_space is required` | Upgrade the azd extension: `azd extension upgrade azure.ai.agents` (needs 1.3.1+). |
| `optimize` rewrites `metadata.yaml` with `tool_file:` | Expected; `tool_file` is the key the loader reads. |
| Optimizer baseline scores 1.0, no candidate beats it | The evaluator is too lenient. Use a rubric evaluator (`scripts/create_rubric_evaluators.py`) and a strong judge model instead of only `builtin.task_adherence` with a mini model. |
| `instruction is required for optimization` when optimizing a prompt agent from the CLI outside an azd project | Use the portal wizard (Part 4), or pass a request file with `target_configuration` and `optimization_configuration.baseline_agent_configuration.system_prompt` via `--config`. |
| 409 `identity changed during version creation` | Two deploys of the same hosted agent ran concurrently. Run one at a time. |
| Insights run shows 0 traces | Traffic older than `--lookback-hours`, or not ingested yet (wait 5–10 min). Check the agent's **Traces** tab. |
| Insights run fails on permissions | Run `scripts/grant_insights_rbac.py`; role assignments take a few minutes to propagate. |
| Project in a different tenant than your default `az login` | Set `AZURE_TENANT_ID`, and optionally an isolated `AZURE_CONFIG_DIR` / `AZD_CONFIG_DIR` in `.env`. |
| Jailbreak prompts return `400 … content management policy` | Expected – the content filter blocked them. |

## Cleanup (optional)

The demo creates only agents, agent versions, one dataset, insight monitors and optimization jobs. To remove
the agents when you are done:

```powershell
.venv\Scripts\python -c "from common.foundry import project_client; c=project_client(); [c.agents.delete(agent_name=n) for n in ('travel-insights-demo','itinerary-optimize-demo','travel-hosted-optimize-demo')]"
```
