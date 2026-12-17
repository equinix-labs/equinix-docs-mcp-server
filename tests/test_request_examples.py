"""Tests for named request examples and their use in tool search."""

import pytest
import yaml
from fastmcp import Client, FastMCP
from fastmcp.tools.base import Tool

from equinix_docs_mcp_server.request_examples import (
    RequestExampleIndex,
    example_arguments,
    named_request_examples,
)
from equinix_docs_mcp_server.tool_search import (
    SCHEMA_TOOL_NAME,
    EquinixSearchTransform,
    summarize_tools,
)

AWS = {"name": "to-aws", "bandwidth": 50}
GCP = {"name": "to-gcp", "bandwidth": 100}


def spec_with(body: dict) -> dict:
    return {"paths": {"/c": {"post": {"requestBody": body}}}}


class TestNamedRequestExamples:
    def test_examples_and_media_level_example(self):
        spec = spec_with(
            {
                "content": {
                    "application/json": {
                        "examples": {
                            "Colo2Colo": {"summary": "s", "value": AWS},
                            "NoValue": {"summary": "skipped"},
                        },
                        "example": GCP,
                    }
                }
            }
        )
        assert named_request_examples(spec, "/c", "POST") == {
            "Colo2Colo": AWS,
            "example": GCP,
        }

    def test_named_example_wins_over_media_example_name(self):
        spec = spec_with(
            {
                "content": {
                    "application/json": {
                        "examples": {"example": {"value": AWS}},
                        "example": GCP,
                    }
                }
            }
        )
        assert named_request_examples(spec, "/c", "post") == {"example": AWS}

    def test_request_body_and_example_refs(self):
        spec = {
            "paths": {
                "/c": {
                    "post": {"requestBody": {"$ref": "#/components/requestBodies/B"}}
                }
            },
            "components": {
                "requestBodies": {
                    "B": {
                        "content": {
                            "application/json": {
                                "examples": {
                                    "A": {"$ref": "#/components/examples/A"},
                                    "Bad": {"$ref": "#/components/examples/Nope"},
                                }
                            }
                        }
                    }
                },
                "examples": {"A": {"value": AWS}},
            },
        }
        assert named_request_examples(spec, "/c", "post") == {"A": AWS}

    @pytest.mark.parametrize(
        "spec",
        [
            {},
            {"paths": {}},
            {"paths": {"/c": {"get": {}}}},
            {"paths": {"/c": {"post": {}}}},
            {"paths": {"/c": {"post": {"requestBody": "odd"}}}},
            {"paths": {"/c": {"post": {"requestBody": {"content": []}}}}},
            {"paths": {"/c": {"post": {"requestBody": {"$ref": "#/nope"}}}}},
            {"paths": {"/c": {"post": {"requestBody": {"$ref": "http://x"}}}}},
            {"paths": {"/c": {"post": {"requestBody": {"content": {"a": 1}}}}}},
            {"paths": {"/c": None}},
            {"paths": []},
        ],
    )
    def test_odd_shapes_give_empty(self, spec):
        assert named_request_examples(spec, "/c", "post") == {}


def make_index() -> RequestExampleIndex:
    index = RequestExampleIndex()
    index.add(
        "t",
        {
            "Colo2Colo-Dot1q": 1,
            "Fcr2Sp-Aws": 2,
            "Fcr2Sp-Azure": 3,
            "Port2Aws_Direct": 4,
        },
    )
    return index


class TestIndex:
    def test_add_ignores_empty_and_names_keep_order(self):
        index = make_index()
        index.add("empty", {})
        assert index.names("empty") == []
        assert index.names("missing") == []
        assert index.names("t")[0] == "Colo2Colo-Dot1q"
        assert index.payload("t", "Fcr2Sp-Aws") == 2

    def test_exact_match_is_case_insensitive(self):
        assert make_index().resolve("t", "fcr2sp-aws") == ("Fcr2Sp-Aws", ["Fcr2Sp-Aws"])

    def test_single_word_match_ignores_separators(self):
        assert make_index().resolve("t", "azure") == ("Fcr2Sp-Azure", ["Fcr2Sp-Azure"])
        assert make_index().resolve("t", "colo 2 colo") == (
            "Colo2Colo-Dot1q",
            ["Colo2Colo-Dot1q"],
        )

    def test_ambiguous_returns_candidates(self):
        assert make_index().resolve("t", "aws") == (
            None,
            ["Fcr2Sp-Aws", "Port2Aws_Direct"],
        )

    def test_no_match_returns_all_names(self):
        name, candidates = make_index().resolve("t", "oracle")
        assert name is None
        assert candidates == make_index().names("t")

    def test_unknown_tool(self):
        assert make_index().resolve("zzz", "aws") == (None, [])


class TestExampleArguments:
    PARAMS = {"properties": {"name": {}, "bandwidth": {}, "projectId": {}}}

    def test_object_payload_unchanged(self):
        assert example_arguments(AWS, self.PARAMS) == AWS

    def test_unknown_keys_without_body_property(self):
        assert example_arguments({"other": 1}, self.PARAMS) is None

    def test_non_object_goes_to_body(self):
        patch = [{"op": "replace", "path": "/name", "value": "x"}]
        params = {"properties": {"id": {}, "body": {}}}
        assert example_arguments(patch, params) == {"body": patch}

    def test_mismatched_object_with_body_property(self):
        params = {"properties": {"body": {}}}
        assert example_arguments(AWS, params) == {"body": AWS}

    def test_non_object_without_body_property(self):
        assert example_arguments([1], self.PARAMS) is None

    def test_missing_properties(self):
        assert example_arguments(AWS, {}) is None


def make_tool(name: str = "fabric_createConnection") -> Tool:
    def fn() -> None:
        return None

    return Tool.from_function(fn, name=name).model_copy(
        update={
            "parameters": {
                "type": "object",
                "properties": {"name": {}, "bandwidth": {}},
            }
        }
    )


class TestSummary:
    def test_line_and_footer(self):
        index = RequestExampleIndex()
        index.add("fabric_createConnection", {"A": 1, "B": 2, "C": 3, "D": 4})
        text = summarize_tools([make_tool()], index)
        assert "\nRequest examples: 4, e.g. `A`, `B`, `C`\n" in text
        assert "`example`" in text.split("\n\n")[-1]

    def test_fewer_than_three(self):
        index = RequestExampleIndex()
        index.add("fabric_createConnection", {"A": 1})
        text = summarize_tools([make_tool()], index)
        assert "Request examples: 1, e.g. `A`" in text

    def test_unchanged_without_examples(self):
        tool = make_tool()
        plain = summarize_tools([tool])
        assert summarize_tools([tool], RequestExampleIndex()) == plain
        assert "Request examples" not in plain
        assert "`example`" not in plain


def make_server(index: RequestExampleIndex | None) -> FastMCP:
    mcp = FastMCP("test")

    @mcp.tool(name="fabric_createConnection")
    def create(name: str, bandwidth: int) -> dict:
        return {}

    @mcp.tool(name="fabric_getPorts")
    def get_ports() -> dict:
        return {}

    mcp.add_transform(EquinixSearchTransform(request_examples=index))
    return mcp


def example_index() -> RequestExampleIndex:
    index = RequestExampleIndex()
    index.add(
        "fabric_createConnection",
        {"Fcr2Sp-Aws": AWS, "Fcr2Sp-Gcp": GCP, "Port2Aws": {"weird": 1}},
    )
    return index


async def schema_text(server: FastMCP, **args) -> str:
    async with Client(server) as client:
        result = await client.call_tool(SCHEMA_TOOL_NAME, args)
    return result.content[0].text


class TestTransform:
    @pytest.mark.asyncio
    async def test_search_shows_examples(self):
        async with Client(make_server(example_index())) as client:
            result = await client.call_tool(
                "search_tools", {"query": "create connection"}
            )
        text = result.content[0].text
        assert (
            "Request examples: 3, e.g. `Fcr2Sp-Aws`, `Fcr2Sp-Gcp`, `Port2Aws`" in text
        )
        assert "returns one ready-to-use payload" in text

    @pytest.mark.asyncio
    async def test_schema_lists_example_names(self):
        text = await schema_text(
            make_server(example_index()), name="fabric_createConnection"
        )
        definition = yaml.safe_load(text)
        assert definition["requestExamples"] == ["Fcr2Sp-Aws", "Fcr2Sp-Gcp", "Port2Aws"]
        assert "inputSchema" in definition

    @pytest.mark.asyncio
    async def test_schema_without_examples_is_unchanged(self):
        for index in (None, RequestExampleIndex()):
            text = await schema_text(make_server(index), name="fabric_getPorts")
            assert "requestExamples" not in yaml.safe_load(text)

    @pytest.mark.asyncio
    async def test_exact_example(self):
        text = await schema_text(
            make_server(example_index()),
            name="fabric_createConnection",
            example="fcr2sp-aws",
        )
        result = yaml.safe_load(text)
        assert result["tool"] == "fabric_createConnection"
        assert result["example"] == "Fcr2Sp-Aws"
        assert result["arguments"] == AWS
        assert "inputSchema" not in result

    @pytest.mark.asyncio
    async def test_word_match(self):
        text = await schema_text(
            make_server(example_index()),
            name="fabric_createConnection",
            example="gcp",
        )
        assert yaml.safe_load(text)["example"] == "Fcr2Sp-Gcp"

    @pytest.mark.asyncio
    async def test_raw_body_when_arguments_do_not_fit(self):
        text = await schema_text(
            make_server(example_index()),
            name="fabric_createConnection",
            example="port2aws",
        )
        result = yaml.safe_load(text)
        assert result["requestBody"] == {"weird": 1}
        assert "arguments" not in result
        assert "raw request body" in result["note"]

    @pytest.mark.asyncio
    async def test_ambiguous_lists_candidates(self):
        text = await schema_text(
            make_server(example_index()),
            name="fabric_createConnection",
            example="aws",
        )
        assert "Fcr2Sp-Aws, Port2Aws" in text
        assert "arguments" not in text

    @pytest.mark.asyncio
    async def test_no_match_lists_all(self):
        text = await schema_text(
            make_server(example_index()),
            name="fabric_createConnection",
            example="oracle",
        )
        assert "Fcr2Sp-Aws, Fcr2Sp-Gcp, Port2Aws" in text

    @pytest.mark.asyncio
    async def test_tool_without_examples(self):
        text = await schema_text(
            make_server(example_index()), name="fabric_getPorts", example="aws"
        )
        assert "no request examples" in text
