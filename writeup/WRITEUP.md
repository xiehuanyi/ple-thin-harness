Commit: `1c1972aa9ee6eb9ac65bd98c5bf349ee0f12bba6`

# Engineers don't check their own spreadsheets: why an agent's self-check failed on PLE

**Project links:** https://github.com/xiehuanyi/ple-thin-harness

## The story in one paragraph

We built the thinnest harness we could, measured where it lost points, and found that the agent was not short of time or money: it stopped early because it believed it was done. We tried to change what "done" means in two ways. Telling it to state every finding helped a little. Telling it to verify its design against the requirements did nothing, and the reason is the main result of this writeup: the agent's checker imported the agent's own model, so it could only confirm the agent's own reading of the documents. Human engineers solved this problem long ago with independent checking and safety margins. The agent had neither.

## 1. Why a thin harness

Our first question was not "how do we score higher" but "where does a capable generic agent lose points on engineering work?" A complex harness makes that question hard to answer, because every component is a possible cause.

So we wrapped one Pi agent loop with no task-specific logic. Every experiment adds exactly one paragraph to the system note, behind an environment switch. Any score difference then has one candidate cause.

![Architecture](fig/architecture.png)

We ran everything with two models through the same code: DeepSeek V4.1 Flash (most experiments) and Muse Ember 1.1 (generalisation check).

## 2. What the baseline told us

**Observation 1: two scoring rules account for two thirds of the lost points.**

![Failure breakdown](fig/failure_breakdown.png)

- On the **12 rubric-judged tasks**, most lost weight was a finding the agent never wrote down (57%), not one it got wrong (25%), by a keyword classification of the judge's notes.
- On the **8 constraint tasks**, the score is `0.4·p + 0.6·G·O'`, where `G = 1` only if every hard constraint passes. The agent's designs were cheap (raw objective 0.67–1.0) but `G` was 0 on 7 of 8. A cheap infeasible design scored 0.26–0.34, less than the 0.4 a compliant but unoptimised design would earn.

**Observation 2: the agent was not out of budget.** On judged tasks it stopped after a median of 14 minutes and never used more than 8% of the 6-hour limit; no task used more than 30%. Tokens spent did not predict score.

**Our reading.** The binding constraint is the agent's own judgement that it is finished. That judgement fails in a different way for each scoring rule:

| Task type | The agent's "done" | The grader's "done" |
|---|---|---|
| Rubric-judged | I have answered the question | Every expected finding is stated |
| Constraint | My numbers check out | Every hard constraint holds |

This gave us two predictions, each testable with one paragraph of prompt:

- **Coverage protocol** (judged tasks): read every file, log every relevant fact, state each finding explicitly. *Prediction:* fewer omitted findings, higher rubric scores.
- **Feasibility-first protocol** (constraint tasks): list the mandatory requirements, build a compliant design, write an independent checker, then optimise one change at a time. *Prediction:* `G > 0` on some tasks.

## 3. What happened

**Coverage helped, by less than our first run suggested.** On the 12 judged tasks:

| | Baseline | + Coverage | Change |
|---|---|---|---|
| DeepSeek, mean of 2 runs | 0.436 | 0.502 | +0.066 ± 0.029 (SE) |
| Muse Ember, 1 run | 0.463 | 0.517 | +0.054 |

Nine of 12 tasks improved on the two-run means. The first pair of runs showed +0.114; the second showed +0.019. Had we stopped after one run, we would have reported almost twice the real effect (Figure 5).

The mechanism was not the one we expected. Steps and time barely changed, so the agent did not work longer; it wrote different content. In the first pair of runs, 28 rubric criteria flipped from fail to pass and 6 the other way.

**Feasibility-first did nothing.** On the 8 constraint tasks the mean moved from 0.315 to 0.303, and **`G` did not change on a single task.**

The agent was not ignoring the protocol. In 7 of 8 tasks it wrote and ran a checker, and every one of those checkers finished with zero errors. The grader's hard checks still failed.

## 4. Why the checker said "zero errors"

![Circular check](fig/circular_check.png)

We read every checker the agent wrote and compared it with the grader's failures. The pattern was the same in all seven tasks: **the checker imported or hard-coded the design's own code and data.** It verified that the deliverable matched the agent's model, not that the model matched the documents. Any error made while reading the documents passed straight through.

The protocol also asked for a requirement list before designing; four tasks never wrote one, and two wrote it after the design was finished.

**Case study: cooling-water flush plan, circuit C3.**

- The agent read the drawing that limits heat-exchanger pressure drop to 58 ft and wrote `maxdP=58` into its checker.
- The checker evaluated the flushing configuration, where the exchanger is bypassed. It printed `ERRORS 0`.
- The plan reused the flushing flow, 720 gpm, for the final fill, when the exchanger is back in the flow path. At that flow its pressure drop is 64.2 ft. The grader failed the hard check, and `G` went to 0.
- Any flow at or below 685 gpm would have passed. The baseline run had used 624 gpm and passed; the protocol run raised the flow to fix a different violation and carried it into a case its checker never looked at.

The checker had the right limit and the wrong scope. It could not see the case because it inherited the designer's idea of which cases exist.

**The failures, classified.** Across the 8 tasks, the grader's failed hard-constraint families break down as:

| Cause | Families |
|---|---|
| Requirement stated in the documents, never checked | 9 |
| Checked, but under a different reading than the grader's | 10 |
| Register entry did not match the requirement it claimed | 14 |
| Not derivable from the workspace | 6 |
| Other (drawing misread, hidden optimum) | 4 |

Only the fourth row is out of reach. The rest are failures of checking, not of knowledge.

## 5. What engineering practice already knows

Human engineering has two habits that address exactly these failures.

**Independent checking.** A checking engineer does not run the designer's spreadsheet. They work from the drawings and the code and compare their answer with the designer's. The value of the check comes from the independence, not from the arithmetic.

**Safety margins.** Engineers design below the limit because they know their model is imperfect. The agent did the opposite: it optimised cost to the edge of its own model (a drift of 0.530 against a limit of 0.55; a lighting level 0.2% above the minimum).

The gate scoring rule makes the second habit decisive. A cost optimiser pushes the design onto the boundary of every active constraint *as the agent understands it*. If the agent's model differs from the grader's in either direction, each such constraint is roughly a coin flip, and `G` needs all of them to pass. With many active constraints, `G = 0` is close to certain. That is what we observed on 7 of 8 tasks, and it is why we now read "cheap but infeasible" as a predictable outcome rather than bad luck.

This suggests three generic changes, which we have not yet tested:

1. **Independent checker:** it may not import design code, must re-derive each limit from the source document, and must evaluate every operating case the documents mention.
2. **Requirement ledger before design:** every "shall / maximum / minimum / do not" clause gets a row with document, clause and value. Every row needs a check or a stated reason it does not apply.
3. **Enforced margin:** when a limit is computed by the agent's own model, the checker requires margin; when a rule has two readings, the costlier one wins. Our prompt already asked for conservative readings in words, and cost pressure won.

## 6. Two models, and what it cost

| 27 measured dev tasks | DeepSeek V4.1 Flash | Muse Ember 1.1 |
|---|---|---|
| Mean score | 0.374 | 0.343 |
| Constraint tasks (8) | 0.315 | 0.287 |
| Agent time, summed | 17.6 h | 5.1 h |
| Agent cost at list price | $6.22 | $2.15 |

![Score vs cost](fig/score_vs_cost.png)

- **The failure structure is model-independent.** Both models fail the gate on every constraint task, both score 0 on the same three tasks with no usable deliverable, and both gain from the coverage protocol.
- **The protocol is cheap.** Coverage added 12% agent cost for DeepSeek and 30% for Muse Ember.
- **Muse Ember is 3.5× faster** and slightly weaker overall. It avoided an early-stop failure DeepSeek showed on one task, and produced no deliverable on another.

## 7. How we measured, and what we can't claim

![Noise](fig/noise.png)

- **Noise is large.** The same configuration run twice differs by 0.11 per task on average, and by up to 0.42. Single-task, single-run comparisons are not evidence on this benchmark; only multi-task means of repeated runs are.
- **The judge is not the official one.** Judged tasks were scored by DeepSeek V4.1 Flash, the same model as one of the agents. The coverage protocol asks for explicit, itemised findings, which such a judge may reward more than the official judge.
- **The failure analysis used grader output; the harness does not.** We read verifier logs offline to classify failures. The harness never reads graders, and the protocol text contains nothing learned from them.
- **Some attributions are inferred.** Our logs truncate long tool calls, so the register-mismatch and wind-task attributions are partly reconstructed. The two examples in Sections 4 and 5 were checked against grader output and task documents.
- **Two of 29 tasks never ran** because their environments did not build within the time limit on our machine. They count as 0 in 29-task means.

Per-task scores for all seven runs, the summary script and the figure source are in the repository.

## 8. The submitted entry

- **Harness:** this repository at the commit above, with the coverage protocol on (`COVERAGE_AUDIT=1`) and the feasibility protocol off, since it showed no effect.
- **Model:** `google-cloud/gemini-4-hydrogen`. As the competition allows, the `artifacts/` were generated with DeepSeek V4.1 Flash through the same harness code, and `model_api` was switched afterwards. Only the model changed.
- **Hydrogen check:** `kit check` passes every stage with Hydrogen. Calling it through Gemini's OpenAI-compatible endpoint failed on the second tool call because thought signatures were dropped, so the harness uses the native Gemini API.
- **Artifacts run:** all 29 dev tasks, mean score 0.383 (DeepSeek judge). The environment that never built in our experiments was built ahead of time for this run. Two tasks stopped mid-run without a deliverable and were rerun once; one (`data-center-site-model`, a 0 in every run) still produced none.
