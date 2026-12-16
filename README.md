# tiresvote-mcp

Independent MCP server for the TiresVote tire catalog and professional tire
tests, served over stdio via FastMCP. Read-only access to the public Tires
Catalog API v2 (`https://api.wheel-size.com/v2/tires/`).

**[v0.2.0 on PyPI](https://pypi.org/project/tiresvote-mcp/0.2.0/)** · [Release notes](https://github.com/driveate/tiresvote_mcp/releases/tag/v0.2.0) · [Tool reference](https://github.com/driveate/tiresvote_mcp/blob/main/docs/tools-inventory.md) · [Validation](https://github.com/driveate/tiresvote_mcp/blob/main/docs/validation.md)

## Product

The server helps an agent find a tire model, check its known size variants,
compare models and collect professional test results with citations.

TiresVote MCP is developed independently from `wheel-size-mcp`: its own
repository, package, process and releases. Vehicle-to-tire compatibility
(fitment) remains a Wheel Fitment API concern — this server never answers
fitment questions. Both MCP servers can be connected at once; the user's
agent composes them.

## Tools

Exactly 12 read-only tools, all prefixed `tires_`:

| Group | Tools |
|---|---|
| Catalog | `tires_list_brands`, `tires_list_brand_tires`, `tires_get_tire`, `tires_list_sizes`, `tires_list_regions`, `tires_list_performance_categories` |
| Search | `tires_search`, `tires_search_advanced` |
| Evidence | `tires_get_pros_cons`, `tires_list_materials`, `tires_list_tests`, `tires_get_test` |

Parameters, projections and upstream mapping:
[docs/tools-inventory.md](https://github.com/driveate/tiresvote_mcp/blob/main/docs/tools-inventory.md).

### Find a tire by barcode or EU label

Barcode lookup, EPREL lookup and size registrations require version
0.2.0 or later. Existing clients can continue to use text search and the
default size list.

Use `tires_search` with one argument per lookup. Send identifiers as
strings to preserve leading zeros. These examples resolve to the same
Nexen Winguard Ice 3 in 185/60 R15 88T XL.

| Known identifier | Arguments |
| --- | --- |
| EAN-13 | `{"gtin":"8807622223389"}` |
| GTIN-14 | `{"gtin":"08807622223389"}` |
| EPREL registration | `{"eprel_id":"1973657"}` |

The result pairs the model with a single variant and its matching
registration. An empty result means the catalog has no unique public
match. Use `query` to search by name as before.

To see all registrations for each size, call `tires_list_sizes` with
`{"brand":"nexen","product":"winguard-ice-3","include_registrations":true}`.
The default response still contains size information only. A page may
contain fewer variants than requested so that every registration for a
variant stays together. Follow `next_offset` while `has_more` is true.

Registrations describe catalog variants. Check stock with a retailer and
vehicle compatibility with the Wheel Fitment API.

### Response limits

Responses are compact bounded projections — every tool response is capped
at 40,000 serialized bytes (the ~8k-token per-response budget is an
approximate target, not a hard guarantee) and reports `has_more`/
`next_offset`/`next_page`/`truncated` explicitly so an agent can page
without walking the whole catalog. Nested collections are cut along
explicit navigation routes; reference lists keep categories and countries
whole under the byte guard. A single oversized object with no continuation
(for example one reference entry at `limit=1`) yields a bounded, actionable
error instead of a silent cut.

## Prompts

Four workflow prompts, rendered as bounded plans the agent executes with
the tools above:

- `tire_selection_by_size` — shortlist models with catalog-listed variants
  in a given size (catalog presence, never a stock claim).
- `tire_comparison` — compare 2–4 models on published data.
- `tire_test_explainer` — explain a professional test, relating results to a
  requested size without mixing them.
- `tire_model_brief` — compile a cited dossier on one model.

One resource: `config://status` — a safe configuration snapshot (key
presence only, never the key).

Not in scope for v1: the shared article catalog, third-party top charts,
standalone user reviews, the Editorial API, current pricing/stock, data
mutations and a custom rating algorithm.

## Installation

Requires Python >= 3.12 and [uv](https://docs.astral.sh/uv/).

### From PyPI via `uvx` (recommended)

```sh
uvx tiresvote-mcp --version
```

If `uvx` still runs an older version, run `uvx --refresh tiresvote-mcp --version`.
Update any explicit version pin to `0.2.0` and restart your MCP client to
reload the tool definitions. Keep the existing `WHEELSIZE_API_KEY`.

MCP client configuration (Claude Desktop, Claude Code, Cursor, etc.):

```json
{
  "mcpServers": {
    "tiresvote": {
      "command": "uvx",
      "args": ["tiresvote-mcp"],
      "env": { "WHEELSIZE_API_KEY": "<your key>" }
    }
  }
}
```

### From a source checkout

```sh
uv sync --dev          # installs the package plus dev tools
uv run tiresvote-mcp   # serves MCP over stdio
```

`uv sync` does not put an unqualified `tiresvote-mcp` on your global PATH —
it lives in the project `.venv`. For MCP client configuration use an
absolute invocation. The uv path below is an example — replace it with the
absolute path of the `uv` executable on your machine (`which uv`), and the
project path with your checkout:

```json
{
  "mcpServers": {
    "tiresvote": {
      "command": "/opt/homebrew/bin/uv",
      "args": [
        "--directory", "/absolute/path/to/tiresvote_mcp",
        "run", "--no-sync", "tiresvote-mcp"
      ],
      "env": { "WHEELSIZE_API_KEY": "<your key>" }
    }
  }
}
```

or the installed entry point directly:

```json
{
  "mcpServers": {
    "tiresvote": {
      "command": "/absolute/path/to/tiresvote_mcp/.venv/bin/tiresvote-mcp",
      "env": { "WHEELSIZE_API_KEY": "<your key>" }
    }
  }
}
```

## Configuration

| Variable | Required | Meaning |
|---|---|---|
| `WHEELSIZE_API_KEY` | yes (for real calls) | Tires/Wheel Fitment API key — the same key works for both APIs; sent upstream as the `user_key` query parameter |
| `TIRES_API_BASE_URL` | no | API origin override, default `https://api.wheel-size.com`. Origin only — no path, query or credentials |
| `TIRES_API_HOST_HEADER` | no | Explicit `Host` header for local routing/gateways |

The server reads the **process environment only** — `.env` files are not
auto-loaded; [.env.example](https://github.com/driveate/tiresvote_mcp/blob/main/.env.example) documents the variables but is not
a config mechanism. Set the key in the MCP client's server `env` block (as
above) or in the process environment.

The API key is never echoed back: it is redacted from surfaced URLs, error
messages, logs and the `config://status` resource.

## Running

From the source checkout use `uv run`; a bare `tiresvote-mcp` works only in
a shell/venv where the package's console script is explicitly installed or
activated:

```sh
uv run tiresvote-mcp                    # serves MCP over stdio
uv run tiresvote-mcp --version          # prints the package version
uv run tiresvote-mcp --transport stdio  # stdio is the only transport in v1
uv run python -m tiresvote_mcp          # equivalent entry point
```

## Development and verification

```sh
uv sync --dev
uv run ruff check .
uv run pytest -m "not integration"   # offline suite; no network
uv build                             # wheel + sdist in dist/
```

Offline tests never touch the network: HTTP is mocked (respx/MockTransport)
and a socket/DNS-level guard fails any real egress attempt.

A stdio handshake checker ships in `scripts/check_stdio.py` — the server
command goes after `--`, and `--timeout SECONDS` bounds each response wait:

```sh
# source checkout
uv run --no-sync python scripts/check_stdio.py -- python -m tiresvote_mcp
# installed wheel
python3 scripts/check_stdio.py -- tiresvote-mcp
```

### Opt-in live smoke

`tests/test_integration.py` exercises all 12 tools and the surface
(tools/list, prompts/list, `config://status`) against production — 12 GETs
at most, `max_retries=0`, tiny limits. It runs ONLY when both the
`--run-live` flag and the `WHEELSIZE_API_KEY` environment variable are
present; the default suite stays offline even if the key is set:

```sh
WHEELSIZE_API_KEY='<your key>' uv run pytest -m integration --run-live
```

See the [validation record](https://github.com/driveate/tiresvote_mcp/blob/main/docs/validation.md) for the 12-request smoke
suite and the [live results](https://github.com/driveate/tiresvote_mcp/blob/main/docs/live-validation.md) for the 17 public
GET operations checked on 16 December 2026. The
[contract probe](https://github.com/driveate/tiresvote_mcp/blob/main/scripts/probe_live_contracts.py) covers the original
endpoints.

### Known gaps

- Rate-limit (429) behavior was intentionally not probed upstream.
- No live sample of flotation-size serialization (`overall_diameter`/
  `section_width` mode fields) has been found yet.
- Variant-level (mode-only) RunFlat contribution to catalog `runflat=true`
  is implemented upstream but unobserved live.

## Documentation

- [AGENTS.md](https://github.com/driveate/tiresvote_mcp/blob/main/AGENTS.md) — where an agent should start and which docs to read.
- [CONTEXT.md](https://github.com/driveate/tiresvote_mcp/blob/main/CONTEXT.md) — domain terminology.
- [Architecture](https://github.com/driveate/tiresvote_mcp/blob/main/docs/architecture.md) — modules, configuration and workflows.
- [Tool contracts](https://github.com/driveate/tiresvote_mcp/blob/main/docs/tools-inventory.md) — the 12 tools and parameter mapping.
- [API knowledge](https://github.com/driveate/tiresvote_mcp/blob/main/docs/api-knowledge.md) — formats, limits, errors and data provenance.
- [Validation record](https://github.com/driveate/tiresvote_mcp/blob/main/docs/validation.md) — reproducible checks and outcomes.
- [Live validation](https://github.com/driveate/tiresvote_mcp/blob/main/docs/live-validation.md) — recorded production evidence.
- [Scenario checks](https://github.com/driveate/tiresvote_mcp/blob/main/docs/scenarios.md) — manual tool-choice evaluation.
- [Implementation plan](https://github.com/driveate/tiresvote_mcp/blob/main/docs/implementation-plan.md) — stages and acceptance criteria.
- [Separation ADR](https://github.com/driveate/tiresvote_mcp/blob/main/docs/adr/0001-independent-mcp.md) — why this is a separate product.
- [Swagger snapshot](https://github.com/driveate/tiresvote_mcp/blob/main/docs/reference/README.md) — offline schema reference.

## API

Public base URL: `https://api.wheel-size.com/v2/tires/` —
[Swagger](https://api.wheel-size.com/v2/tires/swagger/). The key is sent
upstream as the `user_key` query parameter; it must not appear in MCP
responses, logs or stored fixtures.

## License

MIT — see [LICENSE](https://github.com/driveate/tiresvote_mcp/blob/main/LICENSE).
