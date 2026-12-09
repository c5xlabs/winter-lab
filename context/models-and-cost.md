# Models and cost

What a trial runs on and what it costs, and why neither can be read off Claude Code's own report.

## Name the model by its full ID

Write `model = "claude-sonnet-5-5"`, never an alias like `sonnet`: an alias resolves when each trial starts, so a model
released mid-experiment splits the experiment across two models, and the arm fingerprint cannot see it. Each trial
record's `models` lists the model that actually answered (from the session's `modelUsage`); every trial of an experiment
must show the same one before its verdict means anything.

Claude Code passes an ID it does not know straight to the API, with an `unrecognized_model` warning. The trial runs, but
Claude Code has no prices for that model: its `modelUsage` entry shows `"costBasis": "unknown"`. On Claude Code 2.1.292,
`claude-haiku-5-5` was such a model; newer releases may know it. Check `costBasis` before trusting any dollar figure.

## Price trials from tokens, not from `total_cost_usd`

`total_cost_usd` is Claude Code's estimate, and it has been wrong both ways. On review-harness-ablation-3 (Sonnet 5.5)
it said $1.20 for $1.04 of tokens: it priced Sonnet 5.5 cache reads at $0.20/MTok, but the published price is $0.10. On
review-harness-ablation-4 (Haiku 5.5, `costBasis: "unknown"`) it said $3.70 for $0.11. The verdict's cost column is
still that estimate.

To price a trial, take its token totals from the transcript's closing `result` event (`modelUsage.<model>`:
`inputTokens`, `cacheCreationInputTokens`, `cacheReadInputTokens`, `outputTokens`) and the current per-MTok prices from
`https://platform.claude.com/docs/en/about-claude/pricing.md`. Two traps:

- **Per-call output is partial in the stream.** An `assistant` event's `usage.output_tokens` undercounts; sum outputs
  from the `result` event. A call's input-side fields (`input_tokens`, `cache_read_input_tokens`,
  `cache_creation_input_tokens`, and `cache_creation.ephemeral_5m/1h_input_tokens`) are reliable per call — dedupe by
  `message.id`.
- **Some models price each request by its prompt length.** Claude Haiku 5.5 bills a request whose prompt (input + cache
  reads + cache writes) is over 100,000 tokens at 5× its base rates. Check each call's prompt length before applying a
  rate; no call in review-harness-ablation-4 crossed it.

Published prices on 2026-10-15, per MTok (input / 5m write / 1h write / cache read / output) — re-check before use:

| Model                        | Input | 5m write | 1h write | Cache read | Output |
| ---------------------------- | ----- | -------- | -------- | ---------- | ------ |
| Sonnet 5.5                   | $2    | $2.50    | $4       | $0.10      | $10    |
| Haiku 5.5 (prompt ≤ 100k)    | $0.10 | $0.125   | $0.20    | $0.01      | $0.50  |
| Haiku 5.5 (prompt over 100k) | $0.50 | $0.625   | $1       | $0.05      | $2.50  |

## Never show a trial a budget

`--max-budget-usd` puts a line in the model's context ("USD budget: $0/$5; $5 remaining"), and the Agent tool's own
guidance already tells a session to weigh token cost before spawning. A Claude trial that sees a budget declines to
delegate ("reviewing the diff myself … since the budget is tight"); the fleet passes none. The driver passes it only
when the experiment sets `budget_usd_per_trial`; bound a trial with `timeout_s` instead.

## Cache lifetime

Claude Code picks the prompt-cache TTL by auth: the 1-hour TTL on a Claude subscription within its included usage, the
5-minute TTL on an API key, a cloud provider, or a subscription drawing on usage credits. A trial lasts under a minute
and is never resumed, so the 1-hour write premium (2× input, against 1.25× for 5 minutes) buys nothing; at API prices it
was about 70% of review-harness-ablation-3's cost. Set the TTL per process with `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` (main
conversation) or `FORCE_PROMPT_CACHING_5M=1` (subagents too); both work under `--setting-sources project,local`, and the
`ephemeral_5m/1h_input_tokens` split in a call's `usage.cache_creation` confirms which applied. The driver does not set
it yet.

On a subscription, token prices are a measure, not a bill. Whether the TTL changes how fast a plan's included usage is
used up is not documented: neither the weighting of cache writes, reads, and input against plan usage, nor whether plan
usage is counted in tokens or cost. Ask Anthropic support, or measure it with paired batches at each TTL.
