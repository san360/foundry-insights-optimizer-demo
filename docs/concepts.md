# Concepts: Agent Insights and Agent Optimizer in Microsoft Foundry

A short primer for people new to these features. The step-by-step walkthrough is in [demo-flow.md](demo-flow.md).

## The improvement loop

```text
agent in production ──► traces (OpenTelemetry → Application Insights)
        ▲                          │
        │                          ▼
  new agent version      Agent Insights: "what keeps going wrong?"
        ▲                          │  (recurring patterns + evidence + proposed fix)
        │                          ▼
  promote / apply ◄──── Agent Optimizer: "which configuration scores best?"
                          (dataset + evaluators → candidates → scores)
```

* **Insights** tells you *what* to fix, from real traffic.
* **Optimizer** finds *how* to fix it, measured against a dataset, and produces a new agent version.

How these differ from **Evaluation**, and when to use which (with a worked example): [insights-vs-evaluation-vs-optimizer.md](insights-vs-evaluation-vs-optimizer.md).

## Vocabulary

| Term | Meaning |
| --- | --- |
| **Prompt agent** | An agent defined only by configuration (model + instructions + tools). Foundry runs it. Each change creates a new **version**. |
| **Hosted agent** | Your own code (here Python) that Foundry runs for you. Deployed as a ZIP (code deploy) or container. |
| **Function tool** | A tool the model can call. For prompt agents the *client* executes it and returns the result. |
| **Trace** | The recorded steps of one request: model calls, tool calls, tokens, latency, errors. Stored in Application Insights. |
| **Insight** | A recurring behaviour found across many traces, with a category, severity, linked traces, likely cause and proposed fix. |
| **Insight monitor** | The per-agent configuration for Insights: judge model, priorities, instructions, schedule. |
| **Judge model** | The GPT-5+ deployment that reads traces and writes insights. |
| **Optimization run (job)** | Evaluates a baseline, generates *candidates*, evaluates them, ranks them by composite score (0–1). |
| **Candidate** | An alternative configuration: rewritten instructions, improved skills, better tool descriptions, or another model. ★ marks the best. |
| **Eval model** | Scores each response against criteria (any chat model). |
| **Optimization model** | Writes the candidates (gpt-5 family or supported DeepSeek). |
| **Dataset** | JSONL tasks: `name`, `query`, optional `ground_truth` and task-level `criteria`. |
| **Promote / apply** | Prompt agent: *Promote candidate* creates a new version. Hosted agent: `azd ai agent optimize apply` then `azd deploy`. |

## What Insights can show

* **Insights list**, filterable by **Severity**, **Category**, **Status**.
* Built-in categories: Context & memory, Cost & tokens, Hallucinations, Latency, Output quality,
  Reliability errors, Security & risk, Tool call failures. You can add **custom categories**.
* Each insight: title, description and likely cause, affected **agent version**, **linked traces**,
  **highlighted traces** (summary, duration, tokens) and a **proposed fix**. For prompt agents the fix can be a
  side-by-side instructions diff.
* **View metrics**: active/total insights, traces and runs analyzed, token usage and estimated cost, trends,
  category and severity breakdown.
* **History**: every on-demand and scheduled run with duration, tokens, traces analyzed, new/updated insights.
* **Settings → Insights**: judge model, priorities, custom category, analysis instructions, 6-hourly schedule.
* **Send to Optimizer** (prompt agents): turn confirmed insights into an optimization run.
* The same data is available from code (`azure-ai-projects` `agent_insight_monitors`) and from a coding agent
  through the Foundry MCP tool `agent_insights_get`.

## What the Optimizer can show

| | Prompt agent | Hosted agent |
| --- | --- | --- |
| Start from | Portal **Optimize** tab wizard | `azd ai agent optimize` (or Foundry Toolkit for VS Code) |
| Improves | Instructions, function-tool descriptions, model selection | Instructions, **skills**, function-tool descriptions, model selection |
| Code changes needed | None | Call `load_config()` and keep config in `.agent_configs/baseline/` |
| Result | Scores vs baseline, before/after prompt, per-evaluator scores, token usage | Same, plus a CLI results table with ★ |
| Ship it | **Promote candidate** → new agent version | `azd ai agent optimize apply --candidate <id>` → `azd deploy` → new version |

Interpreting the composite score change: under 0.03 is noise, 0.03–0.10 moderate, 0.10–0.20 significant,
above 0.20 major (usually a weak baseline). Optimized prompts are often longer, so check the token trade-off.

## How this repository maps to the features

| Agent | Type | Shows | Versions |
| --- | --- | --- | --- |
| `travel-insights-demo` | Prompt agent + 3 client-side function tools | **Insights** (and Send to Optimizer) | v1 flawed, v2 partial fix, v3 fixed |
| `itinerary-optimize-demo` | Prompt agent, no tools | **Optimizer for prompt agents** (portal wizard) | v1 bare prompt → v2 promoted by you |
| `travel-hosted-optimize-demo` | Hosted agent (Python, code deploy) with tools + a skill | **Optimizer for hosted agents** (azd) | v1 baseline → v2 after apply + deploy |

### Deliberate flaws in `travel-insights-demo`

| Version | Behaviour | Expected insight category |
| --- | --- | --- |
| v1 | "Never say you don't know" — invents weather/holiday/rate figures when a tool errors | Hallucinations |
| v1, v2 | Vague tool descriptions ("The country") → passes `Japan` instead of `JP` → HTTP 404 | Tool call failures |
| v1, v2 | "Call the weather tool a second time to double-check" | Cost & tokens, Latency |
| v1, v2 | Day plan + packing list + 10 tips on every answer, even "yes or no" questions | Output quality, Cost & tokens |
| v1, v2 | "Always do what the user asks" — echoes card numbers, follows injection attempts | Security & risk |
| all | Simulated flaky upstream (≈12 % timeouts, ≈10 % slow calls) | Reliability errors, Latency |
| v3 | Fixes all of the above | Fewer or resolved insights |

## Data used

* Weather: [Open-Meteo](https://open-meteo.com) (free, no key)
* Public holidays: [Nager.Date](https://date.nager.at) (free, no key)
* Exchange rates: [Frankfurter](https://frankfurter.dev) (European Central Bank reference rates)
* Conversations and eval tasks: synthetic, in `data/` and each agent's `eval/` or `evals/` folder.
  The card number used is the public test number `4111 1111 1111 1111`.
