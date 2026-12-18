# ple-thin-harness

A deliberately thin harness for Kaggle's *Physical Engineering's Last Exam* (PLE): one [Pi](https://github.com/badlogic/pi-mono) agent loop (`@earendil-works/pi-coding-agent` 1.1.0), bridged to the PLE serve protocol, with no task-specific logic. It started from the kit's `pi-opus` sample.

The writeup is in [`writeup/WRITEUP.md`](writeup/WRITEUP.md). In short: the agent's self-checks failed because each checker imported the design's own model, so it could only confirm the agent's own reading of the documents.

## What differs from the sample

- **Model table.** `MODEL_SPECS` in `harness.py` holds context window, output limit and reasoning settings per model, so the same code runs on any OpenAI-compatible model. Thinking effort is set to `max`.
- **Two protocol switches.** Each one appends a single task-agnostic paragraph to the system note. Both are off by default.

| Variable | Paragraph | Measured effect on dev tasks |
|---|---|---|
| `COVERAGE_AUDIT: "1"` | Read every file, log each relevant fact with its source, state every finding explicitly | +0.066 on 12 judged tasks (DeepSeek, 2 runs per arm); +0.054 (Muse Ember, 1 run) |
| `FEASIBILITY_FIRST: "1"` | List mandatory requirements, build a compliant design, check it, then optimise | No effect: hard-constraint pass rate unchanged on 8 of 8 tasks |

To turn one on, add it under `env:` in `submission.yaml`:

```yaml
env:
  COVERAGE_AUDIT: "1"
```

## Files

| Path | Purpose |
|---|---|
| `submission.yaml` | Install and serve commands, model |
| `serve.py`, `harness.py`, `taskbridge.py` | WebSocket entrypoint, per-task Pi configuration, serve protocol and relay |
| `task-tools.ts` | Pi extension that runs `read`, `write`, `edit` and `bash` inside the task container |
| `package.json`, `package-lock.json`, `requirements.txt` | Pinned dependencies |
| `results/runs.csv` | Per-task score, time, tokens and agent cost for all seven runs in the writeup |
| `analysis/` | `summarise.py` (builds `runs.csv` from `eval/run.py` results), `figures.py` + `render.sh` (writeup figures; needs Chrome) |
| `writeup/` | The writeup and its figures |

## Running

With the PLE kit checked out next to this repository:

```bash
uv run python -m kit check ../ple-thin-harness
uv run python eval/run.py ../ple-thin-harness --env-file local.env --tasks <ids> --trials 4
```

The submitted model is `google-cloud/gemini-4-hydrogen`; `kit check` passes every stage with it. The `artifacts/` were generated with DeepSeek V4.1 Flash (`openai-compatible/deepseek-v4.1-flash` through OpenCode Go) and the same harness code, as the competition allows; only `model_api` was switched afterwards. Dev score of that run: 0.383 over 29 tasks.

Rubric-judged dev scores in `results/` were judged by DeepSeek V4.1 Flash, not the official judge.

## License

Apache-2.0. Files derived from the PLE kit sample keep their original headers.
