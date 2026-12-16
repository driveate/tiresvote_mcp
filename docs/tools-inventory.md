# Tools inventory — first version

Status: implemented — exactly the 12 `tires_*` tools below are registered.
The registered names, English docstrings and `Field` descriptions are the
authoritative wording; `docs/tool-schemas.json` is a generated snapshot of the
registered input schemas. `tests/test_inventory.py` verifies synchronization
through the registered MCP interface (not by parsing source).

All paths below start with `/v2/tires/` and are invoked via GET.
`brand`, `product`, `slug` are obtained from catalog/search responses; a model
name does not guarantee a match with its slug. Size notation is passed without
slug normalization.

| Tool | Relative API path | Module |
|---|---|---|
| `tires_list_brands` | `/catalog/` | catalog |
| `tires_list_brand_tires` | `/catalog/{brand}/` | catalog |
| `tires_get_tire` | `/catalog/{brand}/{product}/` | catalog |
| `tires_list_sizes` | `/catalog/{brand}/{product}/modes/` | catalog |
| `tires_search` | `/search/`, `/search/by_gtin/` or `/search/by_eprel/` | search |
| `tires_search_advanced` | `/search/advanced/` | search |
| `tires_get_pros_cons` | `/catalog/{brand}/{product}/bnb/` | evidence |
| `tires_list_materials` | `/catalog/{brand}/{product}/materials/` | evidence |
| `tires_list_tests` | `/tests/` | evidence |
| `tires_get_test` | `/tests/{slug}/` | evidence |
| `tires_list_regions` | `/regions/` | catalog |
| `tires_list_performance_categories` | `/performance-categories/` | catalog |

Excluded upstream paths: `/articles/`, `/top-charts/`, `/top-charts/{slug}/`.
A generic read-any-path tool is also not part of the interface.

## Common parameters and bounds

- API pagination: `page: int = 1` (>=1), `per_page: int = 10` (1–20). Sent
  upstream in paginated modes without local slicing. For an exact identifier
  lookup, `page` must be 1 and neither pagination
  parameter is sent upstream.
- MCP pagination of complete upstream lists: `limit: int = 20` (1–50),
  `offset: int = 0` (>=0). These parameters are not sent upstream.
- Arrays: standard MCP JSON Schema `array` + `items`; HTTP — repeated
  query keys. An explicitly empty array is rejected with a hint to remove the
  parameter. **MCP-side bound:** every list parameter accepts at most 20
  values (`maxItems: 20`) — the upstream API documents no such cap; exceeding
  it only produces arbitrarily long URLs.
- Optional booleans are sent only when set; `False` is preserved.
- `ordering` sort: fields `popularity`, `score`, `slug`, optional `-`,
  comma as separator; upstream default `-popularity,-score,slug`.
- Response budget: every tool response is capped at ~40 KB serialized JSON
  (roughly 8–10k tokens — a byte ceiling, not an exact token count).
  Overflowing payloads fail with an actionable error ("Reduce limit/per_page
  or narrow the filters") instead of silently dropping identifiers or
  citations. An extreme single object can exceed the budget even at
  `limit=1` — that is an honest error, not retrievable truncation.
- Nested caps name a continuation route: `regions` ≤10 slugs per row
  (`regions_more`), `rating.tags` ≤8 (`tags_more`), `has_modes` ≤8
  designations per size (`_truncated_sizes`), card `tags`/family lists ≤12/10
  (`tags_more`, `successors_more`, `runflat_models_more`), material/benchmark/
  participant tag lists ≤12 (`*_more`), long text fields are cut with
  `*_truncated: true`. Continuations: `tires_list_sizes` for variants, the
  object's own `canonical_link`/`prooflink`/`url` for text and tags.
  `countries` (regions) and performance-category `description`/`tags` are
  preserved whole because no continuation route exists for them.

## `tires_list_brands`

Filter `price_segments: list[str] | None` → `price_segment`.
MCP `limit`/`offset`. Response: slug, display, price_segment, products_count.
The `premium`, `mid-range`, `economy` segments are present in the schema
snapshot; reference values may change — do not turn the snapshot into a
permanent enum. `price_segment` is a display string and stays `null` when the
brand is unassigned.

## `tires_list_brand_tires`

`brand: str` is required. Filters:

| MCP | API | Type / meaning |
|---|---|---|
| `regions` | `region` | `list[str]`, TiresVote markets |
| `seasons` | `season` | `list[str]`: summer, all, winter |
| `automobile_type` | `automobile_type` | car or suv |
| `runflat` | `runflat` | bool; true = RunFlat only, per live verification |
| `include_discontinued` | `show_discontinued` | bool; true includes discontinued models |
| `include_oe` | `show_oe` | bool; true includes OE models |
| `ordering` | `ordering` | Common sort |

MCP `limit`/`offset`. Upstream returns at most 200 models. The response reports
`total`, `available_count`, `truncated` separately; the next MCP page is
possible only within the actually fetched set. For further search, suggest
refining the filters or using `tires_search_advanced(brands=[...])`.
`counters.modes` can read 0 although variants exist — verify via
`tires_list_sizes`, never infer absence. An unknown brand slug returns an
empty 200 list, not 404.

## `tires_get_tire`

`brand`, `product` are required.
`detail` (Literal['concise', 'full'], default 'concise') controls the projection.
Both modes preserve identity, canonical link, statuses, category,
CoreScore/Popularity and `last_update`. Full mode adds the available
description (≤4000 chars, `description_truncated`), claimed attribute tags and
image within the response budget. The ancestor/successors/runflat_models
relations carry `brand`/`product` slugs usable directly with this tool; a cut
list is reported via `*_more` and the model's `canonical_link` is the
complete-record citation. `full` means completeness of the selected fields,
not removal of the length limit.

## `tires_list_sizes`

`brand`, `product` are required; MCP `limit`/`offset`.
The response preserves `sizing_system`, `text`, geometry, load/speed indices,
XL, M+S and rim protection. Fractional diameters are allowed in the response;
`dual_load_index` appears on lt-metric variants. These are the known current
variants from the catalog; upstream excludes discontinued variants. This tool
cannot check warehouse stock or vehicle fitment.

The local option `include_registrations` defaults to `false`. It never goes
to the upstream service. Omit it or pass `false` to keep the original size
rows. With `true`, every registration stays inside its own variant. An empty
`registrations` array means that the upstream response lists no confirmed
registrations for that variant. If an older response omits the field, MCP
returns `registrations: null` to indicate unknown coverage.

Each registration has nine required members.

| Fields | Validation and interpretation |
| --- | --- |
| `eprel_id`, `eprel_source`, `eprel_url` | A registration number and two nonempty strings. The server builds the citation from the checked ID using `https://eprel.ec.europa.eu/screen/product/tyres/{eprel_id}`. It never follows an upstream link. |
| `type_id`, `tyre_class`, `checked` | Nonempty strings for the type identifier, tire class and date of the source snapshot. |
| `gtin`, `gtin_source` | Both null when a verified barcode is unavailable. A valid GTIN must have a source of `eprel` or `tiresvote`. |
| `eu_label` | All six fields below must be present. Each can have a null value. |

The three grades `fuel_efficiency`, `wet_grip` and `noise_class` are
nonempty strings when known. `noise_db` must be an integer. The grip
flags `snow_grip` and `ice_grip` are booleans. The projection preserves
`false`, zero and null separately. It ignores unrecognized keys and
reports a contract error for a missing member or a malformed value.

An enriched page can contain fewer variants than requested. The server
reduces the page size in memory using the same upstream response until
the page fits the 40,000-byte limit. Each variant stays with all of its
registrations. The returned `limit` is the effective limit. Use the
returned `next_offset` while `has_more` is true. The usual meanings of
`total`, `available_count` and `truncated` still apply. A single variant
that exceeds the budget with its registrations causes a tool error.

## `tires_search`

Supply exactly one of `query`, `gtin` or `eprel_id`. Missing, blank or
mixed selectors fail locally. A query containing digits remains a text
search. Exact lookups never fall back to text search.

Text mode uses upstream `page` and `per_page` pagination and returns
compact model cards with ratings and links. Use it to turn a name into
`brand` and `product` slugs. The upstream `QuerySearchFilterSerializer`
limits the query to 100 characters. Results may include discontinued
models because this route applies no default discontinued, RunFlat or
original equipment filters.

For an exact lookup the client validates the identifier before sending
a request. Each valid lookup uses a single endpoint with the selected
identifier and the usual authentication.

| Selector | Validation | GET path |
| --- | --- | --- |
| `gtin` | GTIN-8, UPC-A, EAN-13 or GTIN-14. Use 8, 12, 13 or 14 ASCII digits including the GS1 mod-10 check digit. Preserve leading zeros. Repeated-digit placeholders are invalid. | `/search/by_gtin/` |
| `eprel_id` | A string of 1 to 12 ASCII digits starting with a nonzero digit. | `/search/by_eprel/` |

In exact mode `page` must be 1. The tool validates the range of `per_page`
but sends neither argument upstream. The result contains `results` with
zero or one `{product, mode}` pair, `total` of 0 or 1 and `has_more: false`.
An empty result means the catalog has no unique public match. Coverage
is partial. The tool requires `meta.count` to agree with the upstream
`data` array. A match must contain exactly one registration for the
requested identifier, allowing for equivalent zero-padded GTINs. A
mismatch raises a contract error.

The product includes model and brand identifiers, display names, season,
a canonical link, rating and up to five model test references. CoreScore
can be null or zero. `tests_more` counts any additional tests. Each test
keeps its `slug`, `title`, `year`, `tire_size`, `place` and `recommend`.
Use `tires_get_test` with the test slug for details. The size used by the
test may differ from the matched variant.

## `tires_search_advanced`

All filters are optional; API `page`/`per_page` and `ordering`.

| MCP | API | Type / meaning |
|---|---|---|
| `brands` | `b` | `list[str]` |
| `regions` | `reg` | `list[str]`, TiresVote markets |
| `seasons` | `s` | `list[str]`: summer, all, winter |
| `automobile_types` | `at` | `list[str]`: car, suv |
| `performance_categories` | `pc` | `list[str]` from the reference |
| `price_segments` | `ps` | `list[str]`, brand segment |
| `production_years` | `y` | `list[int]`, 1900…current year+2 |
| `tire_widths` | `tw` | `list[int]`, 95–525 mm |
| `aspect_ratios` | `ar` | `list[int]`, 20–95 |
| `rim_diameters` | `rd` | `list[int]`, 10–32 inches |
| `speed_indices` | `si` | `list[str]`, exact values, not a lower bound |
| `load_indices` | `li` | `list[int]`, 0–150, exact values, not a lower bound |
| `sizes` | `t` | `list[str]`, e.g. `225/45R17`; original notation. MCP-side bound: each ≤50 chars |
| `include_discontinued` | `np` | bool include flag; live-verified |
| `runflat_filter` | `rf` | bool neutral visibility flag; live-verified asymmetric semantics |
| `include_oe` | `oe` | bool include flag; live-verified |
| `extra_load` | `xl` | bool, variant attribute |
| `mud_and_snow` | `ms` | bool, variant attribute |
| `nordic_winter` | `nw` | bool, model attribute |

Live-verified flag semantics (2026-09-27): `np`/`oe` are plain include flags —
`true` widens the result set, `false` matches omission. `rf` is asymmetric:
omitted applies the upstream default (RunFlat models excluded), `true` adds
them, and explicit `false` ALSO returns them (upstream variant matching) — it
is not an exclusion filter. Hence the neutral name `runflat_filter`. This is
a different parameter from the catalog `runflat` on `tires_list_brand_tires`,
where `true` means RunFlat-ONLY.

The `sizes` list searches for alternatives (OR), not the mandatory presence of
all sizes. For a set of different sizes, confirm each size on the chosen model.
Size fields are combined on a single variant; do not present matches from
different variants as one suitable option. Index parameters specify exact
values; "at least" requirements must not be interpreted as equality.

Preserve `has_modes`: requested size → list of matched designations (capped at
8, `_truncated_sizes` names affected sizes) or null. `{}` means no sizes were
requested. It helps verify a size but does not replace all variant checks;
`tires_list_sizes` is the complete-list route.

## `tires_get_pros_cons`

`brand`, `product` are required. Final signature: a common `limit` (1–50,
default 20) plus **independent** `buy_offset` and `not_buy_offset` (>=0) — each
side returns `{reasons, total, limit, offset, has_more, next_offset?}` and can
be advanced on its own; every call returns both sides' slices of the same
upstream object.

The response preserves per reason: `text` (≤400 chars, `text_truncated` +
`prooflink` is the full-text citation), `prooflink`, `upvotes`.
`data: null` upstream maps to `{"buy": null, "not_buy": null}` plus a `note` —
absent evidence, distinct from two empty lists and never a negative finding.
`has_bnb_reasons` from the card makes it possible to skip an unnecessary call.

## `tires_list_materials`

`brand`, `product` are required; `material_type` → `type`:
article, video, benchmark, link; MCP `limit`/`offset`.
Return type, title, date, source and the available summary.
A benchmark material is not necessarily a professional test: the upstream type
combines several kinds of comparisons. Do not rename every such material into
a pro test. Related articles are allowed; the general article catalog and
top-chart tools are excluded. Cut text is marked (`lead_truncated`,
`text_truncated`, `tags_list_more`); each material's own link is the
full-source citation.

## `tires_list_tests`

`years` (list[int] | None) → `year` (1900…current year+2),
`seasons` (list[str] | None) → `season`, `automobile_type` (car/suv),
API `page`/`per_page`. Response: slug, title, year, season, vehicle type, tested
size, regions, publication date and link.
Upstream has no list filter by size, brand or publisher: do not promise a
search of the full test set by these attributes in a single call.

## `tires_get_test`

`slug` is required; `sizes: list[str] | None` → `has_mode`, each value at most
30 characters (upstream bound), at most 20 values (MCP-side bound).
MCP `limit`/`offset` limits only the participants, preserving the general test
details in a separate `test` header object.
Participant: place, `test_score` (the test's own scale — never compare across
tests), recommend, bounded `description` verdict (`description_truncated`),
`positive_tags`/`negative_tags` (`*_more`) and model identity.
`has_mode` annotates the presence of the requested size on participants; it is
not a tested-size filter and does not promise that all returned participants
have it.

## `tires_list_regions`

MCP `limit`/`offset`. Preserve slug, display, tree_level, countries.
`countries` are preserved whole — no per-region detail route exists — so bound
the response with `limit` under the common response budget.
Use the TiresVote reference, including its hierarchy and aggregated markets.

## `tires_list_performance_categories`

MCP `limit`/`offset`. Preserve slug, display, season (nullable slug/display for
season-agnostic categories), automobile_type, road_conditions, tags and the
full description of intended use. `description`/`tags` are preserved whole —
no per-category detail route exists; an extreme single category may exceed
the response budget even at `limit=1` and then errors honestly.
