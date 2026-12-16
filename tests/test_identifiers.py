"""Identifier lookup and registration projections through the registered MCP interface.

All upstream responses are synthetic fixtures shaped after the public 2026-12-16
schema; HTTP is injected with ``httpx.MockTransport`` and no test uses the network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp.exceptions import ToolError

from tests.conftest import BASE_URL, TEST_SECRET
from tiresvote_mcp.client import TiresClient, TiresSettings
from tiresvote_mcp.projections import MAX_RESPONSE_BYTES
from tiresvote_mcp.server import create_server

FIXTURES = Path(__file__).parent / "fixtures"
GTIN13 = "8807622223389"
GTIN14 = "08807622223389"
EPREL_ID = "1973657"
EPREL_CANONICAL = f"https://eprel.ec.europa.eu/screen/product/tyres/{EPREL_ID}"


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


class Router:
    """Path → payload router for ``httpx.MockTransport``; records requests."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.routes: dict[str, Any] = {}

    def add(self, path: str, payload: Any) -> "Router":
        self.routes[path] = payload
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = self.routes.get(request.url.path)
        if body is None:
            return httpx.Response(404, json={"detail": "unmocked path"})
        return httpx.Response(200, json=body)

    def params(self) -> httpx.QueryParams:
        assert self.requests, "no upstream request was made"
        return httpx.QueryParams(self.requests[-1].url.query)


def _server(router: Router):
    client = TiresClient(
        TiresSettings(base_url=BASE_URL, api_key=TEST_SECRET),
        transport=httpx.MockTransport(router.handler),
    )
    return create_server(client=client)


async def _call(server, name: str, arguments: dict | None = None) -> Any:
    result = await server.call_tool(name, arguments or {})
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


# ---------------------------------------------------------------------------
# Registered input surface
# ---------------------------------------------------------------------------


async def test_identifier_parameters_are_registered_on_existing_tools():
    server = _server(Router())
    tools = {tool.name: tool for tool in await server.list_tools()}

    search_schema = tools["tires_search"].parameters
    props = search_schema["properties"]
    assert set(props) == {"query", "page", "per_page", "gtin", "eprel_id"}
    assert props["query"]["maxLength"] == 100  # unchanged text-search bound
    assert "required" not in search_schema or "query" not in search_schema["required"]
    gtin_spec = json.dumps(props["gtin"])
    eprel_spec = json.dumps(props["eprel_id"])
    assert "pattern" in gtin_spec and "14" in gtin_spec
    assert "pattern" in eprel_spec and "12" in eprel_spec

    sizes_props = tools["tires_list_sizes"].parameters["properties"]
    include = sizes_props["include_registrations"]
    assert include["type"] == "boolean" and include["default"] is False
    assert "local" in include["description"].lower()
    assert "never sent upstream" in include["description"].lower()


# ---------------------------------------------------------------------------
# tires_search exact identifier mode
# ---------------------------------------------------------------------------


async def test_gtin_lookup_path_params_and_bounded_projection():
    router = Router().add("/v2/tires/search/by_gtin/", _fixture("search_by_gtin.json"))
    server = _server(router)

    env = await _call(server, "tires_search", {"gtin": GTIN13, "per_page": 20})

    assert len(router.requests) == 1  # exact lookup is one GET, never a fallback
    request = router.requests[0]
    assert request.url.path == "/v2/tires/search/by_gtin/"
    params = router.params()
    assert params.get("gtin") == GTIN13
    assert params.get("user_key") == TEST_SECRET
    for unexpected in ("query", "eprel_id", "page", "per_page"):
        assert unexpected not in params

    assert env["total"] == 1 and env["has_more"] is False
    assert len(env["results"]) == 1
    assert set(env["results"][0]) == {"product", "mode"}

    product = env["results"][0]["product"]
    assert set(product) == {
        "slug",
        "display",
        "brand",
        "canonical_link",
        "season",
        "rating",
        "tests",
        "tests_more",
    }
    assert product["slug"] == "winguard-ice-3"
    assert product["brand"]["slug"] == "nexen"
    assert product["canonical_link"] == "https://tiresvote.com/catalog/nexen/winguard-ice-3/"
    assert product["rating"]["score"] is None  # null is not coerced to zero
    assert product["rating"]["popularity"] == 41
    assert "stock" not in product and "fitment_notes" not in product

    tests = product["tests"]
    assert len(tests) == 5 and product["tests_more"] == 2
    assert tests[0]["slug"] == "2026-example-winter-test-r15"
    assert tests[0]["tire_size"] == "185/60 R15"
    assert tests[1]["recommend"] is False  # explicit false preserved
    assert tests[2]["recommend"] is None  # null preserved as unknown/data gap
    assert tests[2]["tire_size"] is None and tests[2]["year"] is None
    assert all(set(t) == {"slug", "title", "year", "tire_size", "place", "recommend"} for t in tests)

    mode = env["results"][0]["mode"]
    assert mode["text"] == "185/60 R15 88T XL"
    assert "internal_batch" not in mode and "match_debug" not in env["results"][0]
    registrations = mode["registrations"]
    assert len(registrations) == 1
    registration = registrations[0]
    assert set(registration) == {
        "eprel_id",
        "eprel_source",
        "eprel_url",
        "type_id",
        "tyre_class",
        "checked",
        "gtin",
        "gtin_source",
        "eu_label",
    }
    assert registration["eprel_id"] == EPREL_ID
    assert registration["eprel_url"] == EPREL_CANONICAL  # canonicalized, upstream link never relayed
    assert registration["gtin"] == GTIN14  # leading zero preserved
    assert registration["gtin_source"] == "eprel"
    assert set(registration["eu_label"]) == {
        "fuel_efficiency",
        "wet_grip",
        "noise_class",
        "noise_db",
        "snow_grip",
        "ice_grip",
    }
    assert registration["eu_label"]["ice_grip"] is False
    assert "evil.example" not in json.dumps(env)
    assert "must-not-leak" not in json.dumps(env)
    assert TEST_SECRET not in json.dumps(env)


async def test_eprel_lookup_path_params_and_nullable_values():
    router = Router().add("/v2/tires/search/by_eprel/", _fixture("search_by_eprel.json"))
    server = _server(router)

    env = await _call(server, "tires_search", {"eprel_id": EPREL_ID})

    assert len(router.requests) == 1
    assert router.requests[0].url.path == "/v2/tires/search/by_eprel/"
    params = router.params()
    assert params.get("eprel_id") == EPREL_ID
    for unexpected in ("query", "gtin", "page", "per_page"):
        assert unexpected not in params

    product = env["results"][0]["product"]
    assert product["rating"]["score"] == 0  # zero stays zero, distinct from null
    registration = env["results"][0]["mode"]["registrations"][0]
    assert registration["gtin"] is None and registration["gtin_source"] is None
    assert registration["eu_label"]["fuel_efficiency"] is None
    assert registration["eu_label"]["snow_grip"] is False
    assert registration["eprel_url"] == EPREL_CANONICAL
    assert "evil.example" not in json.dumps(env)


@pytest.mark.parametrize(
    "gtin",
    [
        "12345670",  # GTIN-8
        "036000291452",  # UPC-A / GTIN-12
        GTIN13,  # EAN-13 public specimen
        GTIN14,  # zero-padded GTIN-14 public specimen
        "00000012345670",  # GTIN-8 zero-padded to GTIN-14 length
    ],
)
async def test_valid_gtin_lengths_are_accepted_and_padded_input_is_preserved(gtin):
    router = Router().add("/v2/tires/search/by_gtin/", {"data": [], "meta": {"count": 0}})
    server = _server(router)

    env = await _call(server, "tires_search", {"gtin": gtin, "page": 1})

    assert router.params().get("gtin") == gtin  # leading zeros are not stripped
    assert env["total"] == 0 and env["results"] == [] and env["has_more"] is False
    assert "not proof of absence" in env["note"]


@pytest.mark.parametrize("eprel_id", ["1", "9", "10", EPREL_ID, "999999999999"])
async def test_valid_eprel_lengths_are_accepted(eprel_id):
    router = Router().add("/v2/tires/search/by_eprel/", {"data": [], "meta": {"count": 0}})
    server = _server(router)

    env = await _call(server, "tires_search", {"eprel_id": eprel_id})

    assert router.params().get("eprel_id") == eprel_id
    assert env["total"] == 0 and env["results"] == []


async def test_explicit_null_query_counts_as_omitted_for_exact_lookup():
    router = Router().add("/v2/tires/search/by_gtin/", {"data": [], "meta": {"count": 0}})
    server = _server(router)

    env = await _call(server, "tires_search", {"query": None, "gtin": GTIN13})

    assert env["total"] == 0
    assert router.requests[0].url.path == "/v2/tires/search/by_gtin/"


async def test_numeric_query_stays_on_the_old_text_search_path():
    payload = _fixture("search.json")
    router = Router().add("/v2/tires/search/", payload)
    server = _server(router)

    await _call(server, "tires_search", {"query": GTIN13, "page": 2, "per_page": 3})

    assert len(router.requests) == 1
    assert router.requests[0].url.path == "/v2/tires/search/"
    params = router.params()
    assert params.get("query") == GTIN13  # never inferred as a barcode
    assert params.get("page") == "2" and params.get("per_page") == "3"
    assert "gtin" not in params and "eprel_id" not in params


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"query": None},
        {"query": "pilot sport", "gtin": GTIN13},
        {"query": "pilot sport", "eprel_id": EPREL_ID},
        {"gtin": GTIN13, "eprel_id": EPREL_ID},
        {"gtin": ""},
        {"gtin": "  "},
        {"gtin": "00000000"},  # all-zero identifiers are not valid GTINs
        {"gtin": "0000000000000"},
        {"gtin": "55555555"},  # repeating-digit placeholder despite valid checksum
        {"gtin": "555555555555"},
        {"gtin": "8807622223388"},  # bad GS1 check digit
        {"gtin": "1234567"},  # too short
        {"gtin": "123456789"},  # length 9 is not a GTIN length
        {"gtin": "12345678901"},  # length 11 is not a GTIN length
        {"gtin": "123456789012345"},  # too long
        {"gtin": "880762222338a"},
        {"gtin": "１２３４５６７０"},  # non-ASCII digits rejected
        {"eprel_id": ""},
        {"eprel_id": "0"},
        {"eprel_id": "01973657"},  # leading zero
        {"eprel_id": "1234567890123"},  # 13 digits
        {"eprel_id": "1973657x"},
        {"eprel_id": " 1973657"},
        {"eprel_id": "１２３"},  # non-ASCII digits rejected
    ],
)
async def test_invalid_or_mixed_identifier_inputs_make_no_request(arguments):
    router = Router()
    server = _server(router)

    with pytest.raises(Exception):
        await _call(server, "tires_search", arguments)
    assert router.requests == []


async def test_exact_lookup_rejects_page_other_than_one_before_http():
    router = Router()
    server = _server(router)

    with pytest.raises(ToolError, match="page"):
        await _call(server, "tires_search", {"gtin": GTIN13, "page": 2})
    assert router.requests == []


@pytest.mark.parametrize("per_page", [0, 21])
async def test_per_page_schema_bounds_still_apply_in_exact_mode(per_page):
    router = Router()
    server = _server(router)

    with pytest.raises(Exception):
        await _call(server, "tires_search", {"gtin": GTIN13, "per_page": per_page})
    assert router.requests == []


async def test_exact_endpoint_failure_does_not_fall_back_to_text_search():
    router = Router()  # no exact route: the mock returns 404
    server = _server(router)

    with pytest.raises(ToolError):
        await _call(server, "tires_search", {"gtin": GTIN13})

    assert len(router.requests) == 1
    assert router.requests[0].url.path == "/v2/tires/search/by_gtin/"


async def test_exact_count_mismatch_is_contract_error_not_no_match():
    base = _fixture("search_by_gtin.json")
    cases = []

    empty_but_counted = {"data": [], "meta": {"count": 1}}
    populated_but_zero = dict(base)
    populated_but_zero["meta"] = {"count": 0}
    missing_count = dict(base)
    missing_count["meta"] = {}
    string_count = dict(base)
    string_count["meta"] = {"count": "1"}
    two_matches = {
        "data": [base["data"][0], base["data"][0]],
        "meta": {"count": 2},
    }
    bool_count = {"data": [], "meta": {"count": False}}
    negative_count = {"data": [], "meta": {"count": -1}}
    cases.extend(
        [
            empty_but_counted,
            populated_but_zero,
            missing_count,
            string_count,
            bool_count,
            negative_count,
            two_matches,
        ]
    )

    for payload in cases:
        router = Router().add("/v2/tires/search/by_gtin/", payload)
        server = _server(router)
        with pytest.raises(ToolError):
            await _call(server, "tires_search", {"gtin": GTIN13})


async def test_exact_lookup_requires_exactly_one_matching_registration():
    base = _fixture("search_by_gtin.json")
    variants = []

    missing = json.loads(json.dumps(base))
    missing["data"][0]["mode"].pop("registrations")
    variants.append(missing)

    empty = json.loads(json.dumps(base))
    empty["data"][0]["mode"]["registrations"] = []
    variants.append(empty)

    multiple = json.loads(json.dumps(base))
    registration = multiple["data"][0]["mode"]["registrations"][0]
    multiple["data"][0]["mode"]["registrations"].append(dict(registration))
    variants.append(multiple)

    wrong_gtin = json.loads(json.dumps(base))
    wrong_gtin["data"][0]["mode"]["registrations"][0]["gtin"] = "12345670"
    variants.append(wrong_gtin)

    null_gtin = json.loads(json.dumps(base))
    null_gtin["data"][0]["mode"]["registrations"][0]["gtin"] = None
    variants.append(null_gtin)

    for payload in variants:
        router = Router().add("/v2/tires/search/by_gtin/", payload)
        server = _server(router)
        with pytest.raises(ToolError, match="registration|correspond|exactly one"):
            await _call(server, "tires_search", {"gtin": GTIN13})


async def test_exact_lookup_rejects_malformed_envelope_and_match_rows():
    base = _fixture("search_by_gtin.json")
    missing_rating = json.loads(json.dumps(base))
    missing_rating["data"][0]["product"].pop("rating")
    missing_recommend = json.loads(json.dumps(base))
    missing_recommend["data"][0]["product"]["tests"][0].pop("recommend")
    malformed_payloads = [
        {"data": {}, "meta": {"count": 0}},
        {"data": [{"product": base["data"][0]["product"]}], "meta": {"count": 1}},
        {"data": [{"mode": base["data"][0]["mode"]}], "meta": {"count": 1}},
        missing_rating,
        missing_recommend,
    ]
    for payload in malformed_payloads:
        router = Router().add("/v2/tires/search/by_gtin/", payload)
        server = _server(router)
        with pytest.raises(ToolError):
            await _call(server, "tires_search", {"gtin": GTIN13})


async def test_eprel_lookup_rejects_mismatched_registration_eprel_id():
    payload = _fixture("search_by_eprel.json")
    payload["data"][0]["mode"]["registrations"][0]["eprel_id"] = "1973658"
    router = Router().add("/v2/tires/search/by_eprel/", payload)
    server = _server(router)

    with pytest.raises(ToolError, match="correspond"):
        await _call(server, "tires_search", {"eprel_id": EPREL_ID})


@pytest.mark.parametrize("bad_gtin", ["8807622223388", "55555555"])
async def test_eprel_lookup_rejects_invalid_registration_gtin_evidence(bad_gtin):
    payload = _fixture("search_by_eprel.json")
    payload["data"][0]["mode"]["registrations"][0]["gtin"] = bad_gtin
    payload["data"][0]["mode"]["registrations"][0]["gtin_source"] = "tiresvote"
    router = Router().add("/v2/tires/search/by_eprel/", payload)
    server = _server(router)

    # A bad checksum/placeholder barcode is malformed evidence, never a value to
    # silently replace or drop merely because the lookup key was the EPREL ID.
    with pytest.raises(ToolError, match="gtin"):
        await _call(server, "tires_search", {"eprel_id": EPREL_ID})


async def test_eprel_lookup_preserves_valid_registration_gtin_evidence():
    payload = _fixture("search_by_eprel.json")
    payload["data"][0]["mode"]["registrations"][0]["gtin"] = GTIN14
    payload["data"][0]["mode"]["registrations"][0]["gtin_source"] = "tiresvote"
    router = Router().add("/v2/tires/search/by_eprel/", payload)
    server = _server(router)

    env = await _call(server, "tires_search", {"eprel_id": EPREL_ID})

    registration = env["results"][0]["mode"]["registrations"][0]
    assert registration["gtin"] == GTIN14
    assert registration["gtin_source"] == "tiresvote"


# ---------------------------------------------------------------------------
# tires_list_sizes include_registrations
# ---------------------------------------------------------------------------


async def test_list_sizes_default_and_explicit_false_preserve_old_projection():
    router = Router().add(
        "/v2/tires/catalog/nexen/winguard-ice-3/modes/", _fixture("modes_registrations.json")
    )
    server = _server(router)
    args = {"brand": "nexen", "product": "winguard-ice-3"}

    default_env = await _call(server, "tires_list_sizes", args)
    false_env = await _call(
        server, "tires_list_sizes", {**args, "include_registrations": False}
    )

    assert default_env == false_env
    old_keys = {
        "sizing_system",
        "text",
        "tire_width",
        "aspect_ratio",
        "rim_diameter",
        "overall_diameter",
        "section_width",
        "load_index",
        "dual_load_index",
        "speed_index",
        "extra_load",
        "mud_and_snow",
        "rim_protection",
    }
    assert all(set(row) == old_keys for row in default_env["results"])
    assert len(router.requests) == 2
    for request in router.requests:
        assert "include_registrations" not in httpx.QueryParams(request.url.query)


async def test_list_sizes_include_registrations_projects_every_registration():
    router = Router().add(
        "/v2/tires/catalog/nexen/winguard-ice-3/modes/", _fixture("modes_registrations.json")
    )
    server = _server(router)

    env = await _call(
        server,
        "tires_list_sizes",
        {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
    )

    params = router.params()
    assert "include_registrations" not in params  # local projection flag only

    first, second, third = env["results"]
    assert len(first["registrations"]) == 2  # never flattened onto one identifier
    reg1, reg2 = first["registrations"]
    assert reg1["eprel_id"] == EPREL_ID and reg1["eprel_url"] == EPREL_CANONICAL
    assert reg1["gtin"] == GTIN14 and reg1["gtin_source"] == "eprel"
    assert reg1["eu_label"]["ice_grip"] is False
    assert reg2["eprel_id"] == "1973658"
    assert reg2["eprel_url"] == "https://eprel.ec.europa.eu/screen/product/tyres/1973658"
    assert reg2["gtin"] is None and reg2["gtin_source"] is None
    assert reg2["eu_label"]["fuel_efficiency"] is None
    assert reg2["eu_label"]["snow_grip"] is False and reg2["eu_label"]["ice_grip"] is False

    assert second["registrations"] == []  # known empty collection stays empty
    assert third["registrations"] is None  # absent upstream field means unknown

    assert "evil.example" not in json.dumps(env)
    assert "must-not-leak" not in json.dumps(env)
    assert TEST_SECRET not in json.dumps(env)
    for row in env["results"]:
        for registration in row["registrations"] or []:
            assert set(registration) == {
                "eprel_id",
                "eprel_source",
                "eprel_url",
                "type_id",
                "tyre_class",
                "checked",
                "gtin",
                "gtin_source",
                "eu_label",
            }
            assert set(registration["eu_label"]) == {
                "fuel_efficiency",
                "wet_grip",
                "noise_class",
                "noise_db",
                "snow_grip",
                "ice_grip",
            }


async def test_list_sizes_older_response_without_registrations_maps_unknown_to_null():
    router = Router().add(
        "/v2/tires/catalog/michelin/pilot-sport-4/modes/", _fixture("modes.json")
    )
    server = _server(router)

    env = await _call(
        server,
        "tires_list_sizes",
        {"brand": "michelin", "product": "pilot-sport-4", "include_registrations": True},
    )

    assert env["results"]
    assert all(row["registrations"] is None for row in env["results"])


async def test_list_sizes_registrations_wrong_type_is_contract_error():
    payload = _fixture("modes_registrations.json")
    payload["data"][0]["registrations"] = {"eprel_id": EPREL_ID}
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    with pytest.raises(ToolError, match="registrations"):
        await _call(
            server,
            "tires_list_sizes",
            {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
        )


@pytest.mark.parametrize("bad_gtin", ["8807622223388", "55555555"])
async def test_list_sizes_rejects_invalid_registration_gtin_evidence(bad_gtin):
    payload = _fixture("modes_registrations.json")
    payload["data"][0]["registrations"][0]["gtin"] = bad_gtin
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    with pytest.raises(ToolError, match="gtin"):
        await _call(
            server,
            "tires_list_sizes",
            {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
        )


REGISTRATION_SHAPE_CASES = [
    "snow-string",
    "noise-bool",
    "noise-float",
    "ice-int",
    "class-object",
    "source-object",
    "missing-gtin",
    "missing-eprel-source",
    "missing-eprel-url",
    "missing-eu-label",
    "null-eu-label",
    "missing-label-field",
    "gtin-null-with-source",
    "gtin-present-source-null",
    "bad-source",
    "empty-type-id",
]


def _corrupt_registration(registration: dict, case: str) -> None:
    label = registration["eu_label"]
    if case == "snow-string":
        label["snow_grip"] = "false"
    elif case == "noise-bool":
        label["noise_db"] = True
    elif case == "noise-float":
        label["noise_db"] = 70.0
    elif case == "ice-int":
        label["ice_grip"] = 1
    elif case == "class-object":
        label["fuel_efficiency"] = {"class": "D"}
    elif case == "source-object":
        registration["gtin_source"] = {"extra": "unverified"}
    elif case == "missing-gtin":
        registration.pop("gtin")
    elif case == "missing-eprel-source":
        registration.pop("eprel_source")
    elif case == "missing-eprel-url":
        registration.pop("eprel_url")
    elif case == "missing-eu-label":
        registration.pop("eu_label")
    elif case == "null-eu-label":
        registration["eu_label"] = None
    elif case == "missing-label-field":
        label.pop("noise_class")
    elif case == "gtin-null-with-source":
        registration["gtin"] = None
        registration["gtin_source"] = "eprel"
    elif case == "gtin-present-source-null":
        registration["gtin"] = GTIN14
        registration["gtin_source"] = None
    elif case == "bad-source":
        registration["gtin"] = GTIN14
        registration["gtin_source"] = "supplier"
    elif case == "empty-type-id":
        registration["type_id"] = ""
    else:  # pragma: no cover - guards the parametrization itself
        raise AssertionError(f"unknown registration corruption case: {case}")


@pytest.mark.parametrize("case", REGISTRATION_SHAPE_CASES)
async def test_exact_lookup_rejects_malformed_registration_shapes(case):
    payload = _fixture("search_by_eprel.json")
    _corrupt_registration(payload["data"][0]["mode"]["registrations"][0], case)
    router = Router().add("/v2/tires/search/by_eprel/", payload)
    server = _server(router)

    with pytest.raises(ToolError):
        await _call(server, "tires_search", {"eprel_id": EPREL_ID})


@pytest.mark.parametrize("case", REGISTRATION_SHAPE_CASES)
async def test_list_sizes_rejects_malformed_registration_shapes(case):
    payload = _fixture("modes_registrations.json")
    _corrupt_registration(payload["data"][0]["registrations"][0], case)
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    with pytest.raises(ToolError):
        await _call(
            server,
            "tires_list_sizes",
            {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
        )


async def test_exact_lookup_preserves_valid_label_zero_false_and_null():
    payload = _fixture("search_by_eprel.json")
    label = payload["data"][0]["mode"]["registrations"][0]["eu_label"]
    label["noise_db"] = 0
    label["snow_grip"] = False
    label["ice_grip"] = None
    router = Router().add("/v2/tires/search/by_eprel/", payload)
    server = _server(router)

    env = await _call(server, "tires_search", {"eprel_id": EPREL_ID})

    label_out = env["results"][0]["mode"]["registrations"][0]["eu_label"]
    assert label_out["noise_db"] == 0
    assert label_out["snow_grip"] is False
    assert label_out["ice_grip"] is None


async def test_list_sizes_preserves_valid_label_zero_false_and_null():
    payload = _fixture("modes_registrations.json")
    label = payload["data"][0]["registrations"][0]["eu_label"]
    label["noise_db"] = 0
    label["snow_grip"] = False
    label["ice_grip"] = None
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    env = await _call(
        server,
        "tires_list_sizes",
        {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
    )

    label_out = env["results"][0]["registrations"][0]["eu_label"]
    assert label_out["noise_db"] == 0
    assert label_out["snow_grip"] is False
    assert label_out["ice_grip"] is None


def _dense_registration_payload() -> dict:
    fixture = _fixture("modes_registrations.json")
    registration = fixture["data"][0]["registrations"][0]
    modes = []
    # Mirrors the reviewed production shape: 20 variants carrying 116 registrations.
    for index in range(20):
        mode = dict(fixture["data"][0])
        width = 175 + index
        mode["text"] = f"{width}/60 R15 88T XL"
        mode["tire_width"] = width
        mode["registrations"] = [dict(registration) for _ in range(6 if index < 16 else 5)]
        modes.append(mode)
    assert sum(len(mode["registrations"]) for mode in modes) == 116
    return {"data": modes, "meta": {"count": len(modes)}}


async def test_list_sizes_dense_registrations_adapt_in_memory_without_gaps():
    router = Router().add(
        "/v2/tires/catalog/nexen/winguard-ice-3/modes/", _dense_registration_payload()
    )
    server = _server(router)
    args = {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True}

    rows = []
    offset = 0
    calls = 0
    while True:
        call_args = dict(args)
        if offset:
            call_args["offset"] = offset
        # limit is deliberately omitted on every call: the default 20 is a maximum.
        env = await _call(server, "tires_list_sizes", call_args)
        calls += 1

        assert len(router.requests) == calls  # one upstream GET per tool call, no refetch loop
        assert env["total"] == 20 and env["available_count"] == 20
        assert env["truncated"] is False
        assert env["offset"] == offset
        assert 1 <= len(env["results"]) <= env["limit"] <= 20
        assert len(json.dumps(env, ensure_ascii=False).encode()) <= MAX_RESPONSE_BYTES
        if calls == 1:
            assert env["limit"] == 10
            assert len(env["results"]) == 10
            assert env["next_offset"] == 10
            assert "offset=10" in env["hint"]

        rows.extend(env["results"])
        if not env["has_more"]:
            break
        assert env["next_offset"] == env["offset"] + len(env["results"])
        offset = env["next_offset"]
        assert calls < 10

    assert calls == 2
    assert len(router.requests) == 2
    assert [row["text"] for row in rows] == [
        f"{175 + index}/60 R15 88T XL" for index in range(20)
    ]
    assert [len(row["registrations"]) for row in rows] == [6] * 16 + [5] * 4
    assert sum(len(row["registrations"]) for row in rows) == 116


async def test_list_sizes_adaptive_page_preserves_upstream_truncated_semantics():
    payload = _dense_registration_payload()
    payload["meta"]["count"] = 25  # upstream withheld five rows from the fetched list
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    env = await _call(
        server,
        "tires_list_sizes",
        {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
    )

    assert env["total"] == 25
    assert env["available_count"] == 20
    assert env["truncated"] is True
    assert env["limit"] == 10 and env["next_offset"] == 10
    assert "offset=10" in env["hint"]
    assert "truncated by the API" in env["hint"]


async def test_list_sizes_adaptive_page_does_not_swallow_contract_errors():
    payload = _dense_registration_payload()
    payload["data"][15]["registrations"][0]["eu_label"]["snow_grip"] = "false"
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    with pytest.raises(ToolError, match="snow_grip"):
        await _call(
            server,
            "tires_list_sizes",
            {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
        )
    assert len(router.requests) == 1


async def test_list_sizes_adaptive_reduction_does_not_inflate_hint_or_drop_page(monkeypatch):
    fixture = _fixture("modes_registrations.json")
    registration = fixture["data"][0]["registrations"][0]
    first = dict(fixture["data"][0])
    first["text"] = "175/60 R15 88T XL"
    first["tire_width"] = 175
    first["registrations"] = [dict(registration) for _ in range(104)]
    second = dict(fixture["data"][0])
    second["text"] = "176/60 R15 88T XL"
    second["tire_width"] = 176
    second["registrations"] = []
    payload = {"data": [first, second], "meta": {"count": 2}}
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)
    args = {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True}

    direct = await _call(server, "tires_list_sizes", {**args, "limit": 1})
    assert len(router.requests) == 1
    exact_budget = len(json.dumps(direct, ensure_ascii=False).encode())
    monkeypatch.setattr(
        "tiresvote_mcp.tools.catalog.MAX_RESPONSE_BYTES", exact_budget
    )

    adapted = await _call(server, "tires_list_sizes", {**args, "limit": 2})

    assert len(router.requests) == 2  # one upstream fetch for each separate tool call
    assert adapted == direct
    assert adapted["limit"] == 1 and adapted["next_offset"] == 1
    assert "offset=1" in adapted["hint"]
    assert len(adapted["results"][0]["registrations"]) == 104


async def test_list_sizes_single_oversize_variant_fails_honestly():
    fixture = _fixture("modes_registrations.json")
    registration = fixture["data"][0]["registrations"][0]
    mode = dict(fixture["data"][0])
    mode["registrations"] = [dict(registration) for _ in range(125)]
    payload = {"data": [mode], "meta": {"count": 1}}
    router = Router().add("/v2/tires/catalog/nexen/winguard-ice-3/modes/", payload)
    server = _server(router)

    with pytest.raises(ToolError, match="single size variant"):
        await _call(
            server,
            "tires_list_sizes",
            {"brand": "nexen", "product": "winguard-ice-3", "include_registrations": True},
        )
    assert len(router.requests) == 1
