"""Tests for the read-only default on API tools and for the whoami tool."""

import json
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import httpx2
import pytest
import yaml
from fastmcp import Client

from equinix_docs_mcp_server.config import APIConfig, AuthConfig, Config, DocsConfig
from equinix_docs_mcp_server.main import (
    ALLOW_WRITES_ENV,
    FILTER_TOOL_NAME,
    WHOAMI_TOOL_NAME,
    EquinixMCPServer,
    allow_writes,
)

ROUTERS = "/fabric/v4/routers"
ROUTER = "/fabric/v4/routers/{routerId}"

FABRIC_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Fabric", "version": "1.0.0"},
    "paths": {
        ROUTERS: {
            "post": {
                "operationId": "createCloudRouter",
                "summary": "Create Router",
                "parameters": [
                    {"name": "dryRun", "in": "query", "schema": {"type": "boolean"}}
                ],
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {"name": {"type": "string"}},
                            }
                        }
                    }
                },
                "responses": {"200": {"description": "ok"}},
            }
        },
        f"{ROUTERS}/search": {
            "post": {
                "operationId": "searchCloudRouters",
                "summary": "Search Routers",
                "requestBody": {
                    "content": {"application/json": {"schema": {"type": "object"}}}
                },
                "responses": {"200": {"description": "ok"}},
            }
        },
        ROUTER: {
            "parameters": [
                {
                    "name": "routerId",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                }
            ],
            "get": {
                "operationId": "getCloudRouterByUuid",
                "summary": "Get Router",
                "responses": {"200": {"description": "ok"}},
            },
            "delete": {
                "operationId": "deleteCloudRouterByUuid",
                "summary": "Delete Router",
                "responses": {"204": {"description": "deleted"}},
            },
            "patch": {
                "operationId": "updateCloudRouterByUuid",
                "summary": "Update Router",
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {"type": "array", "items": {"type": "object"}}
                        }
                    }
                },
                "responses": {"200": {"description": "ok"}},
            },
        },
    },
}

BAS_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Billing Account Service", "version": "2.0.0"},
    "paths": {
        "/billing/v2/billingAccounts/search": {
            "post": {
                "operationId": "searchBillingAccount",
                "parameters": [
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}}
                ],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}

PROJECTS_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Projects", "version": "2.0.0"},
    "paths": {
        "/resourceManager/v2/projects": {
            "get": {
                "operationId": "getAllProjects",
                "parameters": [
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}}
                ],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}

SPECS = {"fabric": FABRIC_SPEC, "bas": BAS_SPEC, "getprojects": PROJECTS_SPEC}

Handler = Callable[[httpx2.Request], httpx2.Response]


def ok(body: Any) -> httpx2.Response:
    return httpx2.Response(200, json=body)


def make_server(
    handler: Handler, families: tuple[str, ...] = ("fabric",), catalog: str = "search"
) -> tuple[EquinixMCPServer, list[httpx2.Request]]:
    """A server whose API requests go to ``handler`` and are recorded."""
    config = Config(
        apis={name: APIConfig(name=name, enabled=True) for name in families},
        auth=AuthConfig(),
        docs=DocsConfig(),
    )
    with patch("equinix_docs_mcp_server.main.Config.load", return_value=config):
        server = EquinixMCPServer("test_config.yaml", tool_catalog=catalog)
    server.spec_manager.has_all_cached_specs = MagicMock(return_value=True)
    server.spec_manager.get_provider_spec = MagicMock(side_effect=SPECS.get)

    sent: list[httpx2.Request] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return handler(request)

    build = server._build_api_client

    def build_with_mock(api_config, spec):
        client = build(api_config, spec)
        client._transport = httpx2.MockTransport(record)
        return client

    server._build_api_client = build_with_mock  # type: ignore[method-assign]
    return server, sent


async def call(server: EquinixMCPServer, tool: str, arguments: dict[str, Any]):
    await server.initialize()
    assert server.mcp is not None
    async with Client(server.mcp) as client:
        return await client.call_tool(tool, arguments, raise_on_error=False)


def text(result) -> str:
    return "\n".join(getattr(block, "text", "") for block in result.content)


@pytest.fixture(autouse=True)
def read_only(monkeypatch):
    """Tests start read-only whatever the developer's environment says."""
    monkeypatch.delenv(ALLOW_WRITES_ENV, raising=False)


class TestAllowWrites:
    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", " 1 "])
    def test_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv(ALLOW_WRITES_ENV, value)
        assert allow_writes()

    @pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "writes"])
    def test_other_values(self, monkeypatch, value):
        monkeypatch.setenv(ALLOW_WRITES_ENV, value)
        assert not allow_writes()

    def test_unset(self):
        assert not allow_writes()


class TestReadOnlyDefault:
    @pytest.mark.asyncio
    async def test_write_is_refused_without_a_request(self):
        server, sent = make_server(lambda r: ok({}))
        result = await call(
            server,
            "call_tool",
            {"name": "fabric_createCloudRouter", "arguments": {"name": "r1"}},
        )

        assert result.is_error
        assert sent == []
        message = text(result)
        assert "fabric_createCloudRouter is a write operation" in message
        assert f"{ALLOW_WRITES_ENV}=1" in message
        # The tool documents dryRun, so the message offers it
        assert '"dryRun": true' in message

    @pytest.mark.asyncio
    async def test_destructive_is_refused_through_filtered_call(self):
        server, sent = make_server(lambda r: ok({}))
        result = await call(
            server,
            FILTER_TOOL_NAME,
            {
                "name": "fabric_deleteCloudRouterByUuid",
                "arguments": {"routerId": "r-1"},
                "query": "@",
            },
        )

        assert result.is_error
        assert sent == []
        message = text(result)
        assert "is a destructive operation" in message
        # No dryRun parameter on this tool, so no dryRun advice
        assert "dryRun" not in message

    @pytest.mark.asyncio
    async def test_write_is_refused_in_full_catalog(self):
        server, sent = make_server(lambda r: ok({}), catalog="full")
        result = await call(
            server, "fabric_updateCloudRouterByUuid", {"routerId": "r-1", "body": []}
        )

        assert result.is_error
        assert sent == []

    @pytest.mark.asyncio
    async def test_get_runs(self):
        server, sent = make_server(lambda r: ok({"uuid": "r-1"}))
        result = await call(
            server,
            "call_tool",
            {"name": "fabric_getCloudRouterByUuid", "arguments": {"routerId": "r-1"}},
        )

        assert not result.is_error
        assert [(r.method, r.url.path) for r in sent] == [
            ("GET", "/fabric/v4/routers/r-1")
        ]

    @pytest.mark.asyncio
    async def test_search_post_runs(self):
        server, sent = make_server(lambda r: ok({"data": []}))
        result = await call(
            server,
            "call_tool",
            {"name": "fabric_searchCloudRouters", "arguments": {}},
        )

        assert not result.is_error
        assert [(r.method, r.url.path) for r in sent] == [
            ("POST", "/fabric/v4/routers/search")
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("dry_run", [True, "true"])
    async def test_dry_run_runs(self, dry_run):
        server, sent = make_server(lambda r: ok({}))
        result = await call(
            server,
            "call_tool",
            {
                "name": "fabric_createCloudRouter",
                "arguments": {"name": "r1", "dryRun": dry_run},
            },
        )

        assert not result.is_error
        assert len(sent) == 1
        assert sent[0].url.params.get("dryRun") == "true"

    @pytest.mark.asyncio
    async def test_dry_run_false_is_refused(self):
        server, sent = make_server(lambda r: ok({}))
        result = await call(
            server,
            "call_tool",
            {
                "name": "fabric_createCloudRouter",
                "arguments": {"name": "r1", "dryRun": False},
            },
        )

        assert result.is_error
        assert sent == []

    @pytest.mark.asyncio
    async def test_writes_allowed(self, monkeypatch):
        monkeypatch.setenv(ALLOW_WRITES_ENV, "1")
        server, sent = make_server(lambda r: ok({"uuid": "r-1"}))
        result = await call(
            server,
            "call_tool",
            {"name": "fabric_createCloudRouter", "arguments": {"name": "r1"}},
        )

        assert not result.is_error
        assert [(r.method, r.url.path) for r in sent] == [("POST", ROUTERS)]

    @pytest.mark.asyncio
    async def test_instructions_say_read_only(self):
        server, _ = make_server(lambda r: ok({}))
        await server.initialize()
        assert server.mcp is not None
        assert "read-only" in (server.mcp.instructions or "")

    @pytest.mark.asyncio
    async def test_write_tools_stay_discoverable(self):
        """Refused tools can still be found and described."""
        server, _ = make_server(lambda r: ok({}))
        result = await call(
            server, "get_tool_schema", {"name": "fabric_createCloudRouter"}
        )
        assert not result.is_error
        assert "dryRun" in text(result)


def identity_api(
    accounts: Any = None, projects: Any = None
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/billing/v2/billingAccounts/search":
            return accounts if isinstance(accounts, httpx2.Response) else ok(accounts)
        if request.url.path == "/resourceManager/v2/projects":
            return projects if isinstance(projects, httpx2.Response) else ok(projects)
        return httpx2.Response(404)

    return handler


ACCOUNTS = {
    "data": [
        {
            "accountNumber": "123456",
            "accountName": "Example Corp",
            "accountId": "C-1",
            "accountStatus": "ACTIVE",
            "isReseller": False,
            "isSubCustomer": False,
            "billingCountry": "United States",
        }
    ]
}

PROJECTS = {
    "pagination": {"offset": 0, "limit": 100, "total": 2},
    "data": [
        {
            "projectId": "p-1",
            "projectName": "Default",
            "parentOrganizationId": "o-1",
            "rootOrgId": "root-1",
            "silentProject": False,
        },
        {
            "projectId": "p-2",
            "projectName": "Lab",
            "parentOrganizationId": "o-2",
            "rootOrgId": "root-1",
        },
    ],
}

ALL_FAMILIES = ("fabric", "bas", "getprojects")


class TestWhoami:
    @pytest.mark.asyncio
    async def test_listed_in_search_catalog(self):
        server, _ = make_server(identity_api(), ALL_FAMILIES)
        await server.initialize()
        assert server.mcp is not None
        async with Client(server.mcp) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
        assert WHOAMI_TOOL_NAME in tools
        annotations = tools[WHOAMI_TOOL_NAME].annotations
        assert annotations is not None and annotations.read_only_hint

    @pytest.mark.asyncio
    async def test_accounts_projects_and_org(self):
        server, sent = make_server(identity_api(ACCOUNTS, PROJECTS), ALL_FAMILIES)
        result = await call(server, WHOAMI_TOOL_NAME, {})

        assert not result.is_error
        identity = yaml.safe_load(text(result))
        assert identity == {
            "accounts": [
                {
                    "accountNumber": "123456",
                    "accountName": "Example Corp",
                    "accountId": "C-1",
                    "accountStatus": "ACTIVE",
                    "isReseller": False,
                    "isSubCustomer": False,
                }
            ],
            "projects": [
                {
                    "projectId": "p-1",
                    "projectName": "Default",
                    "parentOrganizationId": "o-1",
                },
                {
                    "projectId": "p-2",
                    "projectName": "Lab",
                    "parentOrganizationId": "o-2",
                },
            ],
            "organizationId": "root-1",
        }
        assert {r.url.params.get("limit") for r in sent} == {"100"}

    @pytest.mark.asyncio
    async def test_more_projects_than_one_page(self):
        projects = json.loads(json.dumps(PROJECTS))
        projects["pagination"]["total"] = 250
        server, _ = make_server(identity_api(ACCOUNTS, projects), ALL_FAMILIES)
        identity = yaml.safe_load(text(await call(server, WHOAMI_TOOL_NAME, {})))

        assert identity["projectsNote"].startswith("Showing 2 of 250 projects")

    @pytest.mark.asyncio
    async def test_several_organizations(self):
        projects = json.loads(json.dumps(PROJECTS))
        projects["data"][1]["rootOrgId"] = "root-2"
        server, _ = make_server(identity_api(ACCOUNTS, projects), ALL_FAMILIES)
        identity = yaml.safe_load(text(await call(server, WHOAMI_TOOL_NAME, {})))

        assert "organizationId" not in identity
        assert identity["organizationIds"] == ["root-1", "root-2"]

    @pytest.mark.asyncio
    async def test_api_error_is_reported_with_the_rest(self):
        denied = httpx2.Response(403, json={"errorMessage": "Forbidden"})
        server, _ = make_server(identity_api(denied, PROJECTS), ALL_FAMILIES)
        result = await call(server, WHOAMI_TOOL_NAME, {})

        assert not result.is_error
        identity = yaml.safe_load(text(result))
        assert "accounts" not in identity
        assert "403" in identity["errors"]["accounts"]
        assert len(identity["projects"]) == 2

    @pytest.mark.asyncio
    async def test_family_not_configured(self):
        server, _ = make_server(identity_api(ACCOUNTS, PROJECTS), ("fabric", "bas"))
        identity = yaml.safe_load(text(await call(server, WHOAMI_TOOL_NAME, {})))

        assert identity["accounts"][0]["accountNumber"] == "123456"
        assert "not available" in identity["errors"]["projects"]
