# Validation record

## v0.2.0 · 16 December 2026 (UTC)

The [GitHub release](https://github.com/driveate/tiresvote_mcp/releases/tag/v0.2.0)
and [PyPI package](https://pypi.org/project/tiresvote-mcp/0.2.0/) came from
commit `0035583`. The wheel and source archive downloaded from both sites
matched the local build byte for byte. The GitHub release includes
`SHA256SUMS.txt` for both files.

* [CI](https://github.com/driveate/tiresvote_mcp/actions/runs/49879152625)
  passed on Python 3.12 and 3.13. Locally, 325 offline tests passed and
  Ruff found no issues. Both opt-in tests passed separately, exercising
  all 12 tools against the public Tires Catalog API v2.
* A clean Python 3.12.12 environment installed the package directly from
  PyPI with caching disabled. The installed server passed all nine stdio
  checks and reported version `0.2.0`. Both pinned and unpinned `uvx`
  commands resolved to this release.
* The PyPI installation repeated the eight live calls in the table below
  over stdio. Both GTIN forms and the EPREL number returned the same
  registration. Two consecutive Toyo pages returned 116 registrations
  for 20 sizes. A separate offline replay covered all 84 sizes and 349
  registrations in the saved Toyo sample.

## Pre-release identifier checks · 16 December 2026 (UTC)

These checks cover the local release candidate built on v0.1.0 with Python
3.12.12. The published reference is the
[December Swagger snapshot](reference/tires-openapi-2026-12-16.json).
Older live samples, counts and schema hashes below apply to the dates of
those earlier runs.

### Offline suite and package

```sh
uv run pytest -m "not integration" -q
uv run ruff check .
uv build
```

* **325 offline tests passed.** The two opt-in integration tests were
  deselected. A separate run with a synthetic key and no `--run-live`
  skipped both integration tests. Ruff found no issues.
* All 12 registered tools retained their names and matched the documented
  input schemas and descriptions. All declared parameter defaults passed
  JSON Schema validation. The server still has four prompts and the
  `config://status` resource.
* The wheel and source distribution built offline. After installing the
  wheel in an isolated environment outside the checkout, all nine checks
  in `scripts/check_stdio.py` passed. The installed CLI also handled the
  identifier lookups and all 84 variants and 349 registrations of Toyo
  Proxes Comfort over stdio with a local HTTP fixture server.

### Contract checks

The registered tools replayed 11 lookup cases and five full size lists
against saved responses. The lists covered 850 variants, 1,262
registrations and 175 public barcodes. Every registration, including
nullable fields and negative grip flags, matched its source. The same
size calls with default options omitted registration data.

A separate offline check used all 43,569 expected registration records
from a fixed catalog snapshot, including 14,984 GTINs. It preserved real
registration groups and used synthetic size designations to check ordering
and continuation across 1,311 models. With a maximum of 20 rows the
server returned 4,287 pages. With a maximum of 50 it returned 2,205.
Both traversals retained every record, and each page made one mocked GET.
The five models above were also checked with the sizes as published.
A synthetic variant with 106 registrations fit in 39,986 bytes.
Requesting two rows returned the same complete first row and
`next_offset` as requesting a single row. A variant that cannot fit even
on its own still raised a tool error.
These external datasets are validation evidence only. The automated suite
uses small synthetic fixtures in this repository.

### Opt-in production checks

```sh
uv run pytest tests/test_integration.py -m integration --run-live -q
```

With `WHEELSIZE_API_KEY` supplied separately, both opt-in checks passed
through the public Wheel-Size gateway, covering all 12 tools with retries
disabled. Eight additional read-only calls through the registered client
checked the December paths.

| Tool | Arguments | Expected result |
| --- | --- | --- |
| `tires_search` | `{"gtin":"8807622223389"}`, `{"gtin":"08807622223389"}` and `{"eprel_id":"1973657"}` as separate calls | Same Nexen model, size and single registration |
| `tires_list_sizes` | `{"brand":"nexen","product":"winguard-ice-3","include_registrations":true,"limit":3}` | Same first variant as the lookup in this sample |
| `tires_search` | `{"eprel_id":"2749363"}` | Matched registration with a null barcode |
| `tires_search` | `{"eprel_id":"99999999999"}` | No unique match on the check date |
| `tires_list_sizes` | `{"brand":"toyo","product":"proxes-comfort","include_registrations":true}` and then the returned `next_offset` | 10 sizes on each page, 116 registrations total, both pages under 40,000 bytes |

These are observations from one snapshot. Coverage, size order and
pagination can change with the catalog. Follow the returned continuation
instead of hard-coding an offset.

## v0.1.0 baseline

Verification of the local `tiresvote-mcp` release on Python 3.12.0,
2026-09-27. Development commands run from a source checkout with `uv`;
the installed-wheel check runs outside the checkout.

### Offline

```sh
uv sync --dev                          # resolve + install dev group
uv run ruff check .                    # lint
uv run pytest -m "not integration"     # offline suite — no network
uv build                               # wheel + sdist in dist/
```

- `uv sync --dev`, `uv run ruff check .` and `uv build` all passed.
- Offline suite: **224 passed, 2 deselected** (the deselected pair is the
  opt-in live smoke). HTTP is mocked (respx/MockTransport); a socket/DNS
  guard fails any real egress.
- Live gate verified: `uv run pytest -m integration` without `--run-live`
  skips both live tests with **zero network requests**, even when
  `WHEELSIZE_API_KEY` is set in the environment.
- Schema/prompt checks cover the registered tool names, argument metadata,
  English descriptions and prompt safety rules; the eight tool-choice
  cases in [scenarios.md](scenarios.md) are a manual rubric — no paid LLM
  evaluation was run.

### Contract replay (offline)

The 63 successful sanitized responses recorded during live probing were
replayed through the registered FastMCP `Client` with a `MockTransport` —
zero network. 63/63 passed; the largest real-example tool response was
17,800 serialized bytes, under the 40,000-byte per-tool ceiling
(`MAX_RESPONSE_BYTES` in `src/tiresvote_mcp/projections.py`; the ~8k-token
per-response budget is an approximate target, not a hard guarantee).

### Wheel install + stdio handshake

The wheel built by `uv build` was installed into an independent venv from
the built artifact (locked runtime dependencies, no editable source).
From outside the checkout:

```sh
/path/to/venv/bin/python /path/to/checkout/scripts/check_stdio.py -- \
  /path/to/venv/bin/tiresvote-mcp
```

All 9 protocol checks passed: version 0.1.0, 12 tools, 4 prompts, the
`config://status` resource, one mocked brands call, stdout carrying
JSON-RPC only, and a synthetic key absent from output. `check_stdio.py`
takes the server command after `--` (`--timeout SECONDS` bounds each
response wait).

### Live MCP smoke (opt-in)

Run 2026-09-27T16:25:34 UTC against production with the shared key injected
from the environment — never stored or printed:

```sh
WHEELSIZE_API_KEY='<your key>' uv run pytest -m integration --run-live -q
```

`2 passed`, 12 GETs total — one per tool at `max_retries=0` — covering all
12 tools, the 4 prompts and the status resource. The suite is opt-in: it
runs only when both `--run-live` and `WHEELSIZE_API_KEY` are present, and
the default suite stays offline even when the key is set.

### Production traffic totals

- 74 serialized GET probes on all 12 endpoints — upstream contract evidence
  in [live-validation.md](live-validation.md).
- 1 independent catalog GET (brands count cross-check).
- 12 GETs by the MCP smoke above.

87 real production GETs in total. The 63-response replay is fully offline
and does not add to that count.

### Known live gaps

- Rate-limit (429) behavior intentionally not probed upstream.
- No live sample of flotation-size serialization (`overall_diameter`/
  `section_width` mode fields) found.
- Variant-level (mode-only) RunFlat contribution to catalog `runflat=true`
  is implemented upstream but unobserved live.
- The `WS_API_SEARCH_MAX_PAGE_NUMBER` HTML hand-off boundary was verified
  offline only.

### Repository audit

Public documentation, descriptions and code comments are in English.
Final scans found no stored API key or broken local links. The OpenAPI snapshot
is unchanged (sha256 `6d1aef4e1bb09d96bb81ebc55b2543cce534dfc604c02a72dcb56772e3e56e22`).

### Release-hardening verification (2026-12-12)

- **Contract parity vs live `api.tiresvote.com`:** 0 structural diffs between
  live `/v2/swagger/?format=openapi` and `docs/reference/tires-openapi-2026-09-27.json`.
  `RatingSerializer` continues to return `score`, `popularity` and `tags` (now
  populated with CoreScore v2 and Popularity v2.1 values).
- **Offline checks:** `uv run ruff check .` clean; `uv run pytest -m "not integration" -q`
  — **229 passed, 2 deselected** (includes calendar-stable schema tests, slug
  normalization, whitespace trimming, combined `has_more`+`truncated` hints,
  and version/tool-count sync across `pyproject.toml`, `__init__.py`,
  `server.json` and `manifest.json`).
- **Isolated wheel + stdio handshake:** built `dist/v0.1.0/tiresvote_mcp-0.1.0-py3-none-any.whl`
  + sdist, installed into a clean throwaway Python 3.12 venv outside the
  checkout, and ran `scripts/check_stdio.py` — **9/9 protocol checks passed**.
- **Skipped:** live authenticated `tests/test_integration.py` (`--run-live`)
  and PyPI upload (`UV_PUBLISH_TOKEN` not configured in this environment).
