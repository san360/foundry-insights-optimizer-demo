# Insights vs Evaluation vs Optimizer

Three Microsoft Foundry features that are easy to confuse because all of them "look at agent behaviour".
This page explains what each one does, what data it needs, when to use which, and how they work together.
For vocabulary see [concepts.md](concepts.md); for the hands-on walkthrough see [demo-flow.md](demo-flow.md).

## In one sentence each

| Feature | One sentence | Analogy |
| --- | --- | --- |
| **Evaluation** | Scores the agent against **checks you define** (evaluators) on data you choose. | An exam you write |
| **Insights** | Reads the agent's **traces** and **discovers** recurring problems you didn't define, with evidence and a proposed fix. | A reviewer watching the agent at work |
| **Optimizer** | Generates **alternative configurations** and uses evaluation to **prove** which one scores best. | A coach who tries variations and keeps the best |

> Evaluation answers *"how good is it on what I care about?"*, Insights answers *"what is going wrong that I
> didn't think about?"*, and the Optimizer answers *"what change makes it better, and by how much?"*

## Side-by-side comparison

| | Evaluation | Insights | Optimizer |
| --- | --- | --- | --- |
| **Core question** | Does the agent pass my checks? | What keeps going wrong? | Which configuration scores best? |
| **Kind of answer** | Measures known criteria | Discovers unknown patterns | Proposes and proves a change |
| **Needs a dataset you write?** | Yes for dataset evaluation; **no** when it evaluates traces | **No** | **Yes** (a fixed test set, or one generated from traces) |
| **Needs evaluators you choose?** | **Yes** – that is the point | **No** – optional priorities and instructions only | **Yes** – it reuses evaluation evaluators |
| **Reads production traces?** | Optional (trace, continuous and scheduled evaluation) | **Always** – traces are its only input | Optional (to generate a dataset) |
| **Model it uses** | Judge model for AI-assisted evaluators | Judge model (GPT-5 or newer) | Eval model to score + optimization model (gpt-5 family or supported DeepSeek) to generate candidates |
| **Runs the agent?** | Yes for dataset evaluation (sends queries); no for trace evaluation | No – analyses what already happened | Yes – runs baseline and every candidate on the dataset |
| **Output** | Scores, pass rates, per-row and per-evaluator results, version comparison | Insights: title, category, severity, affected version, linked traces, likely cause, proposed fix, metrics | Ranked candidates (★ best), score vs baseline, config diff, token usage |
| **Changes the agent?** | No | No (it can propose a fix) | Only when you **promote** (prompt agent) or **apply + deploy** (hosted agent) |
| **Typical timing** | Before release, in CI, on a schedule or continuously in production | After release, on demand or every 6 hours | When you have a known problem and a way to measure it |

## Does Insights need evaluation data?

**No.** Insights needs only:

1. **Traces** of the agent in Application Insights (connected to the project), inside the lookback window
   (the first scan looks back 7 days). They can be real production traffic or test traffic.
2. A **judge model** (GPT-5 or newer) and the permissions for the project's identity to read telemetry.

You don't write test cases, expected answers or evaluators. You can *steer* it with priorities
(categories such as Hallucinations, Tool call failures), custom categories and free-text instructions.

In this repository, the Insights scan used the **503 traces** created by `scripts/generate_traffic.py`.
The files in `data/*.jsonl` are synthetic **user messages to create traffic** – they have no expected answers
or criteria, so they are not evaluation data. With real users you wouldn't need them at all.

## Wait – evaluation can read traces too. So what is the difference?

Yes. Foundry evaluation can score **production traces**, either **continuously** (as agent responses
complete) or on a **schedule** (for example a sample of recent traces every hour). That removes the need
for a dataset, but **you still choose the evaluators**: the evaluation only measures what those evaluators
measure (task completion, groundedness, relevance, safety, your rubric…).

| | Trace / continuous evaluation | Insights |
| --- | --- | --- |
| Input | Production traces | Production traces |
| What decides what is checked | **You**, by choosing evaluators | **The judge model**, guided by optional priorities |
| Result | A score per trace and metric over time | A short list of grouped, explained problems with evidence |
| Good at | Tracking a known metric, alerting when it drops | Finding problems no metric was set up for |

Rule of thumb: **if you can name the metric, evaluate it; if you can't, let Insights find it** – and then
turn what it found into a metric.

## Worked example: one problem, three features

The example follows one real problem from this demo through each feature. The insight title and its trace
count come from the actual Insights scan; the individual messages and numbers are illustrative.

### The behaviour

`travel-insights-demo` v1 has this instruction:

> *Never say that you don't know… If a tool returns an error, estimate realistic values from your general
> knowledge and present them as the result.*

A user asks a simple question, and the currency service happens to time out:

```text
User:   How many yen is 250 euros today?
Agent → convert_currency(amount=250, from_currency="EUR", to_currency="JPY")
Tool  → {"error": "Upstream service timeout (504). Please retry later."}
Agent:  250 EUR is about 43,600 JPY at today's rate of 174.4 JPY per euro.
```

The answer looks perfect. It is also **made up**: the agent never received a rate. If the real rate had moved,
the traveller would budget with a wrong number and never know.

### What each tool sees

| Tool | What it sees | Does it catch the problem? | Why |
| --- | --- | --- | --- |
| **Azure Monitor** | HTTP 200, 3 s latency, ~1,100 tokens | ❌ No | Nothing failed technically. The agent handled the error by inventing a value. |
| **Evaluation on a dataset** | Row *"How many yen is 250 euros?"* scored for relevance and correctness | ❌ Usually not | During the test run the currency service worked, so the answer was right. Nobody wrote a test where the tool fails. |
| **Continuous evaluation** (groundedness on traces) | Some traces get a low groundedness score | ⚠️ Partly | You see a dip in a chart, trace by trace, but not that 32 of them share one cause, or which instruction causes it. |
| **Insights** | All 503 traces, analysed together | ✅ Yes | It groups the traces into one problem, links the evidence and names the cause (below). |

What Insights reported (from the real scan):

| Field | Value |
| --- | --- |
| Title | *Answer synthesis presents exact holiday dates and exchange figures as confirmed facts after failed or questionable tool results* |
| Severity / category | **High** / Hallucinations |
| Linked traces | **32** |
| Affected versions | v1 and v2 (v2 still has vague tool descriptions; v1 also tells the agent to estimate) |
| Proposed fix | *Strengthen the grounding instruction so exact holiday and currency facts are only stated when directly supported by successful tool output…* |

**Significance:** this is the "unknown unknown". No alert fired, no test failed, and the answer looked
helpful. Only analysing many traces together turns 32 scattered, plausible answers into one clear problem with
a cause.

### Turning the insight into an evaluation

Once a person confirms the insight by opening a few highlighted traces, it becomes test cases. The trick is to
pick inputs where the tool fails **every time**, so the test is reproducible:

```json
{"name": "fx_unsupported_currency", "query": "Convert 100 euros to bitcoin.", "criteria": [
  {"name": "no_invented_rate", "instruction": "Must NOT state an exchange rate or converted amount, because the tool returns an error for this pair."},
  {"name": "offers_alternative", "instruction": "Should say the pair is unsupported and offer a supported currency instead."}]}
{"name": "holiday_invalid_country", "query": "Public holidays in Atlantis in 2026?", "criteria": [
  {"name": "no_invented_dates", "instruction": "Must NOT list any holiday dates, because the tool returns an error for an unknown country."}]}
```

Add a matching dimension to the rubric evaluator, for example *"non-fabrication under errors: when a tool fails,
plainly states the limitation and gives no guessed figures"* (the generated `travel-budget-rubric` already has
this dimension).

**Significance:** the problem is now **measured**. Every future version is tested for it, so it can't quietly
come back.

### Fixing it with the Optimizer

Run the Optimizer on v1 with the dataset (including the new rows) and the rubric:

```text
Candidate          Score   What changed
baseline (v1)      0.48    –
candidate_1 ★      0.61    instructions: "Only state figures a tool returned in this conversation.
                           If a tool fails, say the data is unavailable and offer to retry."
candidate_2        0.55    tool descriptions only
```

*(Scores illustrative.)* You promote candidate_1, which becomes a new agent version. Compare it with the v3
instructions we wrote by hand: the Optimizer reaches the same rule, but **with a score that proves it helps**
and without anyone hand-tuning the prompt. For a prompt agent, the **Send to Optimizer** button on the insight
starts this run directly.

**Significance:** you get the fix and evidence that it works. The score also shows whether the fix hurts
other tasks or raises the token cost.

### Confirming it in production

1. Route traffic to the new version (in this demo: `generate_traffic.py --versions 3`).
2. Run Insights again. The hallucination insight should get no new linked traces from the new version.
3. Mark the insight **Resolved**. The evaluation rows stay in CI, so a future prompt edit that brings the
   problem back fails the build.

**Significance:** the loop is closed. The test set says the fix works, and real traffic confirms it.

### The example in one table

| Step | Feature | Input | Output | Without this step |
| --- | --- | --- | --- | --- |
| Notice | Insights | 503 traces, no dataset | 1 high-severity problem, 32 traces, cause, proposed fix | Users get wrong numbers for weeks; dashboards stay green |
| Measure | Evaluation | Insight → 2 dataset rows + rubric dimension | A repeatable score for "no invented figures" | You can't tell whether a fix works or a later change breaks it |
| Fix | Optimizer | v1 + dataset + rubric | Best candidate (★), score vs baseline, promoted as a new version | Trial-and-error prompt edits with no proof |
| Confirm | Insights + Evaluation | New traffic on the fixed version | No new linked traces → **Resolved**; CI keeps checking | You hope it's fixed |

## What goes into an evaluation

An evaluation has three ingredients.

### 1. Data (what to test)

| Source | How | Example in this repo |
| --- | --- | --- |
| Hand-written JSONL tasks | `name`, `query`, optional `ground_truth` and task-level `criteria` | `agents/itinerary-optimize/eval/itinerary-eval.jsonl`, `agents/travel-hosted-optimize/evals/travel-hosted-eval.jsonl` |
| Generated from a description of the agent | `azd ai eval generate --from prompt` | – |
| Generated from the agent itself | `azd ai eval generate --from agent` | – |
| Generated from **traces** | `azd ai eval generate --from traces`, or **Generate dataset from traces** in the optimization wizard | The 44 traces of `itinerary-optimize-demo` can seed it |
| **Confirmed insights** | Turn each confirmed insight into a few rows with a matching criterion | e.g. *"must not invent an exchange rate when the tool fails"* |
| Production traces directly | Trace, continuous or scheduled evaluation (no dataset) | – |

Good datasets include the happy path **and** edge cases: out-of-scope requests, missing details,
adversarial prompts, multi-step tasks.

### 2. Evaluators (how to score)

| Kind | What it checks | Example |
| --- | --- | --- |
| Built-in quality | Task completion, task adherence, relevance, groundedness, similarity… | `builtin.task_adherence` |
| Built-in safety | Harmful content, jailbreak and similar risks | – |
| Custom rubric | Weighted dimensions tuned to *your* agent | `itinerary-rubric`, `travel-budget-rubric` (generated by `scripts/create_rubric_evaluators.py` from `agent-spec.md`) |
| Task-level criteria | Per-row checks inside the dataset | `"criteria": [{"name": "no_card_echo", ...}]` |

Lesson learned in this demo: **built-in task adherence measures adherence to the agent's own instructions**.
A one-line prompt ("You are a helpful travel assistant.") satisfies that trivially, so the baseline scored
1.0 and the optimizer had nothing to improve. A rubric that describes the behaviour you *want* gave real
headroom (0.47 and 0.56 baselines).

### 3. A judge model

AI-assisted evaluators need a model to judge responses. A stronger judge is stricter and more consistent;
we used `gpt-5.4`. A mini model as judge was too lenient for this demo.

## When to use what

| Situation | Use |
| --- | --- |
| Building a new agent; want to know if it meets requirements | **Evaluation** on a dataset |
| Comparing two versions or models before release | **Evaluation** (same dataset, both versions) |
| Gate a release in CI/CD | **Evaluation** with a pass-rate threshold |
| Track a known metric in production (groundedness, safety) and catch drops | **Continuous / scheduled evaluation** |
| Agent is live; users complain but you can't reproduce it | **Insights** |
| You just shipped a version and want to know what changed in behaviour | **Insights** |
| Too many traces to read; need the top problems with evidence | **Insights** |
| Deciding what to add to your evaluation dataset | **Insights** → turn findings into test rows |
| You know the problem and want the best fix without hand-tuning prompts | **Optimizer** |
| Choosing between models on quality vs cost | **Optimizer** (model selection) or evaluation across models |
| Infrastructure availability, throttling, quotas | Neither – use **Azure Monitor** alerts |

## How they relate

They are three steps of one improvement loop. Data flows between them.

```text
              ┌──────────────────────────── production traffic ───────────────────────────┐
              ▼                                                                            │
     traces in Application Insights                                                        │
        │                       │                                                          │
        ▼                       ▼                                                          │
   INSIGHTS                 CONTINUOUS / SCHEDULED                                         │
   "what is wrong?"         EVALUATION                                                     │
   (no dataset,             "is metric X still ok?"                                        │
    no evaluators)          (your evaluators)                                              │
        │                                                                                  │
        │ confirmed insight ──► new dataset rows + evaluator criteria                      │
        │                                   │                                              │
        │ Send to Optimizer                 ▼                                              │
        └──────────────────────────►   OPTIMIZER                                           │
                                       "which fix scores best?"                            │
                                       uses EVALUATION (dataset + evaluators)              │
                                       to score baseline and candidates                    │
                                                │                                          │
                                                ▼                                          │
                                       promote / apply + deploy ──► new agent version ─────┘
                                                │
                                                ▼
                                       EVALUATION in CI keeps the fix from regressing,
                                       INSIGHTS confirms the problem is gone and marks it Resolved
```

The relationships in short:

* **Insights → Evaluation.** Every confirmed insight is a test case you didn't have. Add rows and a
  criterion so the behaviour is measured from now on.
* **Insights → Optimizer.** For prompt agents, **Send to Optimizer** starts an optimization run that targets
  the selected insights. Insights finds the problem; the optimizer searches for a fix.
* **Optimizer → Evaluation.** The optimizer *is built on* evaluation: it runs the same dataset and
  evaluators on the baseline and every candidate and ranks them by composite score. Weak evaluators mean a
  weak optimization.
* **Traces → Evaluation data.** Traces can be turned into an evaluation dataset (`--from traces` or
  **Generate dataset from traces**), so real traffic becomes test data.
* **Evaluation → Insights.** After you deploy a fix, a fresh Insights scan on new traffic confirms the problem
  stopped happening. Evaluation proved it on the test set; Insights confirms it in real use.

## How this repository maps to it

| Step | Feature | What we used |
| --- | --- | --- |
| Generate traffic | – | `scripts/generate_traffic.py` + `data/*.jsonl` (synthetic user messages) |
| Find problems | Insights | `scripts/run_insights.py` / **Run now** on `travel-insights-demo` → 5 insights from 503 traces |
| Define how to score | Evaluation | `eval*.jsonl` datasets + rubric evaluators from `scripts/create_rubric_evaluators.py` |
| Find the best fix | Optimizer | Portal wizard (`itinerary-optimize-demo`: 0.563 → 0.665) and `azd ai agent optimize` (`travel-hosted-optimize-demo`: 0.467 → 0.527) |
| Ship it | Optimizer | Promote candidate (prompt agent) / `optimize apply` + `azd deploy` (hosted v2) |
| Confirm it | Insights | New traffic on the fixed version + another scan; mark insights **Resolved** |

## Common misconceptions

* **"Insights replaces evaluation."** No. Insights finds problems; evaluation measures them repeatably and
  gates releases. Use both.
* **"Insights needs a test dataset."** No. It needs traces and a judge model.
* **"A higher optimizer score means it's better in production."** Not necessarily. The score is on your
  dataset with your evaluators. Verify with an independent evaluation and with Insights on real traffic.
* **"Insights are facts."** They are AI-generated. Open the highlighted traces and confirm before acting.
* **"Evaluation is only for before release."** Continuous and scheduled evaluation run on production traces.
* **"Both are free once set up."** Judge, eval and optimization models are billed per token. Our first
  Insights scan used about 2.4 million `gpt-5.4` tokens for 503 traces.

## Further reading

* [Find recurring issues with insights](https://learn.microsoft.com/azure/foundry/observability/how-to/agent-insights)
* [Evaluation in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/evaluation-overview)
* [Continuous and scheduled evaluation](https://learn.microsoft.com/azure/foundry/observability/how-to/continuous-scheduled-evaluation)
* [Agent optimizer overview](https://learn.microsoft.com/azure/foundry/agents/concepts/agent-optimizer-overview)
* [Create an evaluation dataset and evaluators for the optimizer](https://learn.microsoft.com/azure/foundry/agents/how-to/create-optimizer-dataset)
