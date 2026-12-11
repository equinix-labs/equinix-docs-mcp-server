"""Tests for the OpenRPC export of the MCP tool catalog."""

import json
import re

import pytest
from test_main import make_server

from equinix_docs_mcp_server.openrpc import (
    COMPONENT_PREFIX,
    HOIST_MIN_CHARS,
    build_openrpc_document,
    collect_tools,
    heading_id,
    render_html,
    render_markdown,
    usage_guide,
)


def ref(name: str) -> dict:
    return {"$ref": COMPONENT_PREFIX + name}


def big_object(marker: str) -> dict:
    """An inline schema large enough to be hoisted."""
    return {
        "type": "object",
        "description": marker + " " + "x" * HOIST_MIN_CHARS,
        "properties": {"id": {"type": "string"}},
    }


def tool(name: str, input_schema: dict, **extra) -> dict:
    return {"name": name, "inputSchema": input_schema, **extra}


def methods_by_name(doc: dict) -> dict:
    return {m["name"]: m for m in doc["methods"]}


def test_tools_become_by_name_methods():
    doc = build_openrpc_document(
        [
            tool(
                "fabric_searchPorts",
                {
                    "type": "object",
                    "properties": {
                        "include": {"type": "string", "description": "Nested"},
                        "id": {"type": "string"},
                    },
                    "required": ["id"],
                },
                description="List ports. Returns every port.",
                tags=["equinix", "fabric", "network"],
                annotations={"readOnlyHint": True},
            )
        ],
        families=["fabric"],
    )

    assert doc["openrpc"] == "1.3.2"
    method = doc["methods"][0]
    assert method["name"] == "fabric_searchPorts"
    assert method["summary"] == "List ports."
    assert method["paramStructure"] == "by-name"
    # Required params come first; the family tag leads and "equinix" is dropped
    assert [p["name"] for p in method["params"]] == ["id", "include"]
    assert method["params"][0]["required"] is True
    assert method["params"][1]["description"] == "Nested"
    assert [t["name"] for t in method["tags"]] == ["fabric", "network"]
    assert method["x-mcp-annotations"] == {"readOnlyHint": True}
    assert method["result"]["schema"] == ref("CallToolResult")
    assert "CallToolResult" in doc["components"]["schemas"]


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Workflow  List Ne Metros", "Retrieve Network Edge metros."),
        ("Network Edge metros", "Network Edge metros"),
    ],
)
def test_summary_skips_titles_derived_from_the_name(title, expected):
    """fastmcp's name-derived default title loses to the description."""
    doc = build_openrpc_document(
        [
            tool(
                "workflow__list_ne_metros",
                {"type": "object"},
                title=title,
                description="Retrieve Network Edge metros. Uses one API call.",
            )
        ],
        families=[],
    )

    assert doc["methods"][0]["summary"] == expected
    # A tool's title must not leak into the document title
    assert doc["info"]["title"] == "Equinix Docs MCP Server"


def test_methods_group_by_family_namespace_not_shared_tags():
    doc = build_openrpc_document(
        [
            tool("billingv1_getInvoice", {}, tags=["billingv1", "billing"]),
            tool("billing_getAccount", {}, tags=["billing"]),
            tool("workflow__list_metros", {}, tags=["workflows"]),
        ],
        families=["billing", "billingv1"],
    )

    leading = {m["name"]: m["tags"][0]["name"] for m in doc["methods"]}
    assert leading == {
        "billingv1_getInvoice": "billingv1",
        "billing_getAccount": "billing",
        "workflow__list_metros": "workflows",
    }


def test_identical_defs_are_shared_and_conflicts_are_suffixed():
    plan = {"type": "object", "properties": {"slug": {"type": "string"}}}
    other_plan = {"type": "object", "properties": {"name": {"type": "string"}}}

    def schema(plan_def: dict) -> dict:
        return {
            "type": "object",
            "properties": {"plan": {"$ref": "#/$defs/Plan"}},
            "$defs": {"Plan": plan_def, "Wrapper": {"$ref": "#/$defs/Plan"}},
        }

    doc = build_openrpc_document(
        [
            tool("a_one", schema(plan)),
            tool("a_two", schema(plan)),
            tool("b_three", schema(other_plan)),
        ],
        families=[],
    )
    schemas = doc["components"]["schemas"]
    methods = methods_by_name(doc)

    one = methods["a_one"]["params"][0]["schema"]
    two = methods["a_two"]["params"][0]["schema"]
    three = methods["b_three"]["params"][0]["schema"]
    # Same content -> same component; conflicting variants are hash-suffixed
    assert one == two
    assert one != three
    for schema_ref in (one, three):
        name = schema_ref["$ref"][len(COMPONENT_PREFIX) :]
        assert name.startswith("Plan_")
        assert name in schemas
    # Unreferenced defs (Wrapper) are pruned
    assert not any(name.startswith("Wrapper") for name in schemas)


def test_repeated_inline_schemas_are_hoisted_but_examples_are_not():
    shared = big_object("Connection")
    example = {"id": "abc", "padding": "y" * HOIST_MIN_CHARS}
    tools = [
        tool(
            name,
            {"type": "object", "properties": {}},
            outputSchema={
                "type": "object",
                "description": name,
                "properties": {
                    "connection": shared,
                    "note": {"type": "object", "example": example},
                },
            },
        )
        for name in ("fabric_getConnection", "fabric_updateConnection")
    ]

    doc = build_openrpc_document(tools, families=["fabric"])

    schemas = doc["components"]["schemas"]
    assert schemas["Connection"] == shared
    for method in doc["methods"]:
        result = method["result"]["schema"]
        assert result["properties"]["connection"] == ref("Connection")
        assert result["properties"]["note"] == ref("Note")
    # The example stays inline in its schema instead of becoming a component
    assert schemas["Note"]["example"] == example
    assert example not in schemas.values()


def test_output_is_deterministic_regardless_of_tool_order():
    tools = [
        tool("b_two", {"type": "object", "properties": {"x": big_object("X")}}),
        tool("a_one", {"type": "object", "properties": {"x": big_object("X")}}),
    ]

    first = build_openrpc_document(tools, families=[])
    second = build_openrpc_document(list(reversed(tools)), families=[])

    assert json.dumps(first) == json.dumps(second)
    assert [m["name"] for m in first["methods"]] == ["a_one", "b_two"]


def test_render_html_links_refs_and_groups_by_family():
    doc = build_openrpc_document(
        [
            tool(
                "fabric_getConnection",
                {"type": "object", "properties": {"c": big_object("Conn")}},
                tags=["equinix", "fabric"],
            ),
            tool(
                "fabric_listConnections",
                {"type": "object", "properties": {"c": big_object("Conn")}},
                tags=["equinix", "fabric"],
            ),
            tool("search", {"type": "object", "properties": {}}, tags=["docs"]),
        ],
        families=["fabric"],
    )

    page = render_html(doc)

    assert 'id="group-docs"' in page
    assert 'id="group-fabric"' in page
    assert page.index('id="group-docs"') < page.index('id="group-fabric"')
    assert 'href="#schema-C"' in page
    assert 'id="schema-C"' in page


def test_render_html_escapes_descriptions():
    doc = build_openrpc_document(
        [tool("x_evil", {}, description="<script>alert(1)</script>")],
        families=[],
    )

    page = render_html(doc)

    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_document_leads_with_the_usage_guide():
    doc = build_openrpc_document([], families=[])

    description = doc["info"]["description"]
    assert description == usage_guide()
    assert not description.startswith("<!--")
    assert "## Credentials" in description
    assert "tools/call" in description


def test_usage_guide_links_resolve_on_the_published_page():
    """Links in the guide must be absolute or point at one of its headings."""
    guide = usage_guide()
    headings = {
        heading_id(h.replace("`", ""))
        for h in re.findall(r"^#+ (.*)$", guide, re.MULTILINE)
    }
    for target in re.findall(r"\]\(([^)\s]+)\)", guide):
        if target.startswith("#"):
            assert target[1:] in headings, target
        else:
            assert re.match(r"https?://", target), target


def test_render_markdown_ids_headings_and_escapes_html():
    html, toc = render_markdown(
        "## Rate Limits, and `Sunsets`\n\n### Sub\n\n<b>raw</b>\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n"
    )

    assert '<h2 id="rate-limits-and-sunsets">' in html
    assert '<h3 id="sub">' in html
    assert toc == [("rate-limits-and-sunsets", "Rate Limits, and `Sunsets`")]
    assert "<b>raw</b>" not in html
    assert "<table>" in html


def test_render_html_shows_the_guide_before_the_tools():
    doc = build_openrpc_document(
        [tool("search", {"type": "object", "properties": {}}, tags=["docs"])],
        families=[],
    )

    page = render_html(doc)

    assert '<h2 id="credentials">' in page
    assert 'href="#credentials"' in page
    assert page.index('id="usage"') < page.index('id="group-docs"')


@pytest.mark.asyncio
async def test_collect_tools_from_server():
    server = make_server(tool_catalog="full")
    await server.initialize()

    tools = await collect_tools(server)
    doc = build_openrpc_document(tools, families=server.config.apis)

    methods = methods_by_name(doc)
    assert "fabric_getPorts" in methods
    assert methods["fabric_getPorts"]["tags"][0] == {"name": "fabric"}
    assert methods["search"]["tags"][0] == {"name": "docs"}
    assert [p["name"] for p in methods["search"]["params"]] == ["query", "limit"]
