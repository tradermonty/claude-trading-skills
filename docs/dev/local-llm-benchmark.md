# Offline local model comparison

Run from the repository root with Python 3.9+ and the standard library.
This is a closed-response benchmark, independent of the hosted smoke runs.
It checks routing, input extraction, copying Python results, and selecting
an explanation. It cannot evaluate open-ended reasoning, verify that a model
actually ran locally, validate the skills themselves, or measure returns.

1. Export the versioned fictional cases with
   `python3 scripts/benchmark_local_llm.py > prompts.json`.
2. For each configuration, send each string in `prompts` unchanged to a
   local runtime in a fresh context at least twice. Use the same number
   of trials for every case and configuration. Keep the chat template,
   hardware and other defaults fixed. Use a pinned model revision and runtime.
   Record the full assistant text (including any fences or extra prose)
   as a JSON string in `reply`. Use JSON null only for an execution failure.
   Record elapsed milliseconds for every attempt, including failures.
3. Save one run per file using the structure below. Replace the suite digest
   with the exported `suite` value. The example illustrates failures only.
   Use public model and runtime identifiers, never credentials or personal
   paths. Keep raw files private and outside version control.
4. Run `python3 scripts/benchmark_local_llm.py --compare baseline.json candidate.json > report.json`.
   The CLI accepts complete, comparable inputs even when every reply fails
   (exit 0). Invalid input or a different suite exits 2.

```json
{
  "suite": "replace-with-exported-digest",
  "model": "example",
  "model_version": "v1",
  "runtime": "local",
  "runtime_version": "1.0",
  "settings": {"seed": 7, "temperature": 0},
  "cases": {
    "equity": [{"latency_ms": 210, "reply": "{}"}, {"latency_ms": 230, "reply": "{}"}],
    "future": [{"latency_ms": 500, "reply": null}, {"latency_ms": 202, "reply": "{}"}],
    "review": [{"latency_ms": 203, "reply": "{}"}, {"latency_ms": 212, "reply": "invalid"}]
  }
}
```

The equity case calls the existing position sizer. The futures case omits
the mandatory entry. The coach case references a fictional trade fixture
and defaults to journaling pending a human decision. Only the equity
calculation runs. The other two cases check the next action.

Each reply must match the specified fields and JSON types exactly, including
the explanation sentence. Key order and JSON whitespace do not affect grades.
The report counts distinct raw replies including formatting differences.
Fewer than two executions cannot establish repeatability. A case passes
only when every trial executes and matches. Regressions are previously
passing cases that now fail. Compare individual trials for changes within
failing cases. Latency is reported separately and never affects grades.
