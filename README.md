# Equinix Docs and API Specifications MCP Server

This project is an experimental Model Context Protocol (MCP) server, for local use and learning, that provides access to Equinix APIs and documentation. This project is not expected to offer high quality (production-ready) results. This is offered for developers learning about MCP, Equinix APIs and documentation, and their potential integration. 

> [!NOTE]
> By default the API tool catalog is collapsed behind `search_tools`, `get_tool_schema` and `call_tool`, so large API catalogs no longer overwhelm the model's context window. Use `--tool-catalog full` to list every generated tool directly.

## Features

- **API Access**: Fetches and caches Equinix API specifications then exposes operationIds as MCP tools.
   - **Per-family providers**: Each API family (Fabric, Network Edge, Billing, Smart View, …) is served by its own OpenAPI provider; tools are namespaced `<family>_<operationId>` (e.g. `fabric_searchConnections`)
   - **Searchable catalog**: API tools are hidden from `tools/list` and discovered on demand via `search_tools`, following the MCP 2026-07-28 progressive-discovery guidance; `--tool-catalog code-mode` enables FastMCP's experimental sandboxed code execution instead
   - **Tool annotations**: API tools carry MCP behavior hints derived from their HTTP method — `GET` is `readOnlyHint`, `PUT`/`DELETE` are `destructiveHint` + `idempotentHint`, `POST`/`PATCH` are neither read-only nor idempotent — and all are `openWorldHint`; an operation's `x-mcp-annotations` extension (e.g. via an overlay) overrides these
   - **Read-only by default**: tools that aren't annotated read-only are refused before any request is sent, unless `EQUINIX_MCP_ALLOW_WRITES=1` is set; a call with `dryRun: true` runs on tools that take it
   - **Request examples**: the named request-body examples in each spec (77 for `fabric_createConnection`) are kept, and `get_tool_schema` with `example` returns one as `call_tool` arguments
   - **Who am I**: `whoami` returns the account numbers, project IDs and organization ID the credentials can use
   - **Cache hints**: `tools/list` and related results carry `ttlMs`/`cacheScope` hints per the MCP 2026-07-28 caching utility
   - **API Authentication**: OAuth2 Client Credentials
   - **Configurable Overlays**: Use overlay specifications to normalize API specs before tools are generated from them
   - **Arazzo Workflows (Experimental)**: Define and execute higher-level workflows chaining multiple API operations
- **Documentation Integration**: Search Equinix documentation via llms.txt and Lunr search, fetch full markdown content
   - OpenAI MCP compatible `search` and `fetch` tools for ChatGPT Connectors and deep research

### Built on docs.equinix.com's agent features

docs.equinix.com describes the formats it publishes for AI agents in [`/AGENTS.md`](https://docs.equinix.com/AGENTS.md). This server uses them directly rather than scraping HTML:

- **llms.txt**: `list_docs` and `find_docs` work from [`/llms.txt`](https://docs.equinix.com/llms.txt), which lists every English page with its title, description and product section, and return page URLs (falling back to `sitemap.xml` if llms.txt is unavailable).
- **Markdown pages**: `fetch` reads each page's `.md` version, which has no navigation, scripts or styling and uses fewer tokens.
- **API catalog**: `--discover-apis` reads the [RFC 9727](https://www.rfc-editor.org/rfc/rfc9727) catalog at [`/.well-known/api-catalog`](https://docs.equinix.com/.well-known/api-catalog) to find OpenAPI specs (see [Supported APIs](#supported-apis)).

Full-text `search` uses the site's own search index (`/search-index.json`). These files are cached and refreshed daily (`docs.cache_max_age_hours` in the configuration). You can also point your agent at `https://docs.equinix.com/AGENTS.md` for the site's guidelines, such as citing page URLs rather than `.md` URLs and never asking users to paste API secrets into a conversation.

## Supported APIs

Any Equinix API specification can be added to the configuration file but operations may need to be filtered and overlays may be needed for this tool to use the spec in the MCP server.
The bundled `apis.yaml` (at `src/equinix_docs_mcp_server/data/config/apis.yaml`) defines API specifications that have been used during development to test behavior; pass `--config` to use your own.

To find catalog APIs not yet configured, run:

```bash
equinix-docs-mcp-server --discover-apis
```

This reads the [RFC 9727](https://www.rfc-editor.org/rfc/rfc9727) API catalog that docs.equinix.com publishes at [`/.well-known/api-catalog`](https://docs.equinix.com/.well-known/api-catalog), takes each API's `service-desc` link to its OpenAPI spec, and prints ready-to-paste `apis.yaml` entries for anything new (AsyncAPI-only entries such as `emgv1` are reported but skipped). Add `--write` to append them to the configuration file directly — the *Discover New APIs* GitHub workflow does exactly that on a weekly schedule (or on demand via workflow dispatch) and opens a PR with the additions. Operations missing an `operationId` get one synthesized automatically during spec processing.

## Quick Start

The **[usage guide](https://equinix-labs.github.io/equinix-docs-mcp-server/)** covers credentials, installing, adding the server to Claude Code and VS Code, environment variables and the tools the server provides. The tool reference for every generated API tool follows the guide on the same page. The guide's source is [`src/equinix_docs_mcp_server/data/USAGE.md`](src/equinix_docs_mcp_server/data/USAGE.md).

In short: documentation tools work without credentials. API tools need Equinix OAuth2 client credentials, which the server reads from the [Equinix CLI](https://github.com/equinix/cli) config file (`~/.config/equinix/equinix.yaml`, set up with `equinix init`) or from `EQUINIX_API_CLIENTID` and `EQUINIX_API_CLIENTSECRET`. Requests go to `https://api.equinix.com` unless `EQUINIX_API_ENDPOINT` or the config file's `equinix_api_endpoint` names another host. With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, add the server to Claude Code with:

```bash
claude mcp add --transport stdio equinix -- uvx --system-certs equinix-docs-mcp-server
```

## Developer installation

To work on this project, clone it and install editable:

```bash
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e '.[dev]'
```

The packaged configuration lives at `src/equinix_docs_mcp_server/data/config/apis.yaml` (with overlays alongside in `data/overlays/`), so with an editable install your edits there take effect directly.

## Server Configuration

The server is configured via the packaged `apis.yaml` (or a file passed with `--config`). This file defines:

- API endpoints and versions
- Authentication methods
- Overlay file locations
- Documentation settings

### Example API Configuration

```yaml
apis:
  fabric:
    auth_type: "client_credentials"
    service_name: "fabric"
    # include: []      # regexes of operationIds to expose (all when omitted)
    # exclude: []      # regexes of operationIds to hide
    # enabled: true
    specs:
      - url: "https://docs.equinix.com/api-catalog/fabricv4/openapi.yaml"
        overlay: "overlays/fabric.yaml"
```

## Overlay Files

Overlay files in the `overlays/` directory normalize API specifications before processing:

- Standardize authentication schemes
- Normalize base paths and servers
- Add consistent tagging
- Handle API-specific quirks

## Tool Catalog Reference (OpenRPC)

The complete tool catalog, including every generated API tool, is published at <https://equinix-labs.github.io/equinix-docs-mcp-server/> as a browsable single-page reference, after the usage guide, with the [OpenRPC](https://open-rpc.org/) document it is rendered from at [`openrpc.json`](https://equinix-labs.github.io/equinix-docs-mcp-server/openrpc.json). Each OpenRPC method is one MCP tool: its by-name params are the tool arguments, sent over MCP as `tools/call` with `{"name": "<method>", "arguments": {...}}`.

The *OpenRPC Docs* workflow generates and lints the catalog on every pull request and uploads it as the `openrpc-docs` artifact. Pushes to `main`, a weekly run (to pick up upstream API spec changes) and manual runs also deploy it to GitHub Pages. The generated files are not committed.

To build the site locally (specs are always refreshed, so the output does not depend on your local cache):

```bash
equinix-docs-mcp-server --export-openrpc site   # writes site/openrpc.json and site/index.html
npx @redocly/cli lint site/openrpc.json         # optional validation
```

Then open `site/index.html` in a browser. `site/` is git-ignored.

## Defining Arazzo Workflows (Experimental)

Workflows are [Arazzo 1.0](https://spec.openapis.org/arazzo/latest.html) documents, run with [arazzo-runner](https://pypi.org/project/arazzo-runner/). List them in the `arazzo` section of `apis.yaml`. Paths resolve relative to the config file's parent directory, and the bundled configuration loads `config/workflows.yaml`:

```yaml
arazzo:
  specs:
    - config/workflows.yaml
```

Each workflow becomes a `workflow__<workflowId>` tool. Its parameters come from the workflow's `inputs` schema, and an `inputs_json` parameter accepts the inputs as one JSON or YAML object. The bundled workflow:

```yaml
arazzo: 1.0.1
info:
  title: Equinix Workflows to get metros
  version: 2.0.0
sourceDescriptions:
  - name: ne
    url: https://docs.equinix.com/api-catalog/networkedgev1/openapi.yaml
    type: openapi
workflows:
  - workflowId: list_ne_metros
    summary: Retrieve Network Edge metros
    steps:
      - stepId: get_metros
        operationId: getMetros
        successCriteria:
          - condition: $statusCode == 200
        outputs:
          metros: $response.body#/data
    outputs:
      metros: $steps.get_metros.outputs.metros
```

Steps call operations from the `sourceDescriptions` specs, not the server's MCP tools. Values pass between steps with runtime expressions such as `$inputs.<name>` and `$steps.<stepId>.outputs.<name>`. When a workflow declares a `bearerToken` input and the caller doesn't supply one, the server fills it in with its own OAuth token.

The server also supports `forEach` on a step, which isn't part of Arazzo 1.0. It runs the step's nested `steps` once per item of a collection, with `$item.<field>` substituted. Only one level of nesting is supported. `data/config/workflows-dcim.yaml` is a larger example that uses it. It isn't loaded by default.

## Development

### Running Tests

```bash
pip install -e '.[dev]'
pytest
```

`tests/test_search_ranking.py` checks how `search_tools` ranks a set of everyday queries (`tests/fixtures/search_queries.yaml`) against a snapshot of the real tool catalog (`tests/fixtures/search_corpus.json`). Run `python tests/test_search_ranking.py` for a table of every case. If a change improves a case, tighten its `within` bound; if it makes a case worse, the test fails. `python scripts/export_search_corpus.py --refresh` regenerates the snapshot from the published specs, and the *Refresh Search Corpus* workflow does this weekly and opens a PR with the ranking results.

See [`docs/SPEC_VETTING.md`](docs/SPEC_VETTING.md) for exercising every generated tool against mock responses, [`docs/SEARCH_FETCH_USAGE.md`](docs/SEARCH_FETCH_USAGE.md) for the documentation `search` and `fetch` tools, and [`docs/INTEGRATION_EXAMPLE.md`](docs/INTEGRATION_EXAMPLE.md) for an example of using them together.

## License

MIT License. See [LICENSE](LICENSE) for details.

## Links

- [Equinix Documentation](https://docs.equinix.com/)
- [Equinix API Documentation](https://docs.equinix.com/equinix-api)
- [FastMCP Framework](https://gofastmcp.com/)
- [Model Context Protocol](https://github.com/modelcontextprotocol)
