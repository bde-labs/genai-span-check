# genai-span-check

Check saved OpenTelemetry GenAI tool call spans for common problems.

[![Checks](https://github.com/bde-labs/genai-span-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/genai-span-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen) ![License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

From a checkout, use the included synthetic sample:

```sh
python3 -B -m genai_span_check samples/clean.json
```

```text
spans: 3, execute_tool spans: 2
tool arguments captured: 2 of 2
tool results captured: 2 of 2
warning: tool arguments or results are present; the values may hold sensitive data
findings: 0 errors, 0 information
```

The output also includes a note about the fixed convention version. Run against a local trace without installing:

```sh
uvx --from git+https://github.com/bde-labs/genai-span-check genai-span-check trace.json
```

Or install the command:

```sh
pipx install git+https://github.com/bde-labs/genai-span-check
genai-span-check trace.json
```


This reads one saved OpenTelemetry trace file (OTLP in JSON form) from an AI agent and checks every "tool call" span against what the OpenTelemetry GenAI semantic conventions say such a span should look like. It also lists old attribute names that the conventions have since renamed and flags a tool called many times in a row with equal arguments. It reads one file. It never contacts a collector, never runs the agent and needs no account. All traces in `samples/` are made up for this project.

Every GenAI convention item read here was marked "Development" and can change. The tool checks a fixed list taken from the semantic-conventions-genai repository at commit `81b5d438519f868a186bff088d9de24aefdb2f6b` (v0.1.0 plus changelog.d); it is not a conformance test suite, and the old-name table will go out of date. "No arguments captured" is not "no loops": by default the conventions do not record tool arguments at all, so the repeat-call check cannot run without them. The rules are written in our own words; no text from the conventions is copied.

## Use

    python3 -B -m genai_span_check.cli [--max-repeat N] [--show-values] TRACE_FILE|-
    bash check

`--max-repeat N` (2 to 1000, default 5) sets how many equal calls in a row are reported. `--show-values` adds the argument value to a repeat-call finding; without it no argument value is ever printed. Exit codes: 1 if any finding is an error, 0 otherwise (information lines never change it), 2 for bad usage or input that is not a recognized trace (`unrecognized-input`).

## Input

JSON of at most 1,000,000 bytes shaped as `resourceSpans[].scopeSpans[].spans[]`. A span's `traceId`, `spanId`, `parentSpanId`, `name`, `kind`, `startTimeUnixNano` and `status.code` are read; `kind` and `status.code` may be a number or the OTLP enum name. Attributes are `{key, value}` entries whose value is read in one of these forms: `stringValue`, `intValue` (a number or a string of digits), `boolValue`, `doubleValue`, `kvlistValue` and `arrayValue`. A JSON string is a string: an exporter that flattens structured arguments to a JSON string is compared as that string. Any other value form is unreadable and never equal to anything. The first occurrence of a repeated key wins.

## Rules

- `execute_tool` spans are those with `gen_ai.operation.name` equal to `execute_tool`. A missing or empty `gen_ai.tool.name` is the error `missing-tool-name`. A span with status ERROR and no `error.type` attribute is the error `missing-error-type`. A span name that does not start with `execute_tool ` plus the tool name (suffixes after the tool name are allowed) is the information `span-name`, and a kind other than INTERNAL (1) is the information `span-kind`.
- The output lists how many `execute_tool` spans carry `gen_ai.tool.call.arguments` and `gen_ai.tool.call.result`. When any is present it prints a warning that the values may hold sensitive data. When none carries arguments it prints that the default content setting is NO_CONTENT and the repeat-call check cannot run, and that check is skipped.
- `old-name` (error) for any span attribute `gen_ai.usage.cache_creation.input_tokens` (use `gen_ai.usage.cache_write.input_tokens`), `gen_ai.workflow.name` (use `gen_ai.agent.name`), `openai.request.service_tier` (use `gen_ai.request.service_tier`) or `openai.response.service_tier` (use `gen_ai.response.service_tier`), on any span.
- `repeat-calls` (error): in one trace, among the `execute_tool` spans of one parent ordered by start time, a run of `--max-repeat` or more spans with the same tool name and structurally equal arguments (maps compare without regard to key order). A span without readable arguments ends a run.

## Not checked

Metrics and log signals, token-cost math, MCP span conventions, sending traces, fixing instrumentation, which frameworks emit `execute_tool` today, and how real exporters write structured values.

## Contributing

Report bugs or propose changes in [issues](https://github.com/bde-labs/genai-span-check/issues). Use [discussions](https://github.com/bde-labs/genai-span-check/discussions) for questions.
