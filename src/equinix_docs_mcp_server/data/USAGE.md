<!--
Usage guide for equinix-docs-mcp-server. The OpenRPC export (--export-openrpc)
puts this file in the document's info.description and renders it at the top of
https://equinix-labs.github.io/equinix-docs-mcp-server/. Keep links absolute or
to headings in this file: relative links have no target on the published page.
-->
This is an experimental [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) server, for local use and learning, that gives an agent the Equinix documentation and the Equinix APIs. Documentation tools work without credentials; API tools need Equinix OAuth2 client credentials.

The tool reference below the guide lists every tool the server can run. Each tool is an OpenRPC method: call it over MCP with the JSON-RPC request `tools/call` and params `{"name": "<method>", "arguments": {<params>}}`. API tools are generated from the Equinix OpenAPI specs and named `<family>_<operationId>`. By default the server lists only the documentation tools plus `search_tools`, `get_tool_schema`, `call_tool`, `call_api_filtered` and `whoami`, and the API tools are reached through them. API tools that change resources are refused unless [writes are allowed](#read-only-by-default).

## Credentials

API tools need an Equinix OAuth2 client ID and secret. The server reads them from the Equinix CLI config file or from environment variables, and the environment variables take priority.

### Equinix CLI config file

The simplest setup is to configure the credentials once for the [Equinix CLI](https://github.com/equinix/cli). The server reads the same file, so no credential environment variables are needed anywhere below.

1. Install the CLI with Homebrew, or download a binary from the [releases page](https://github.com/equinix/cli/releases/latest):

   ```bash
   brew tap equinix/homebrew-tap
   brew install equinix
   ```

2. Run the setup walkthrough:

   ```bash
   equinix init
   ```

   It asks for your client ID and secret, checks them by requesting an OAuth2 token, and saves them to `~/.config/equinix/equinix.yaml`.

   You can also write that file yourself:

   ```yaml
   equinix_client_id: your_client_id
   equinix_client_secret: your_client_secret
   ```

   If the credentials belong to another environment, the file can name its API host too. See [API Endpoint](#api-endpoint).

   ```yaml
   equinix_api_endpoint: https://api.example.com
   ```

### Environment variables

```bash
export EQUINIX_API_CLIENTID="your_client_id"
export EQUINIX_API_CLIENTSECRET="your_client_secret"
```

These are the names the [Equinix Terraform provider](https://github.com/equinix/terraform-provider-equinix) and the Equinix SDKs use. The earlier `EQUINIX_CLIENT_ID` and `EQUINIX_CLIENT_SECRET` still work but are deprecated, and the server logs a warning when it falls back to them.

## Installation

The server is published on [PyPI](https://pypi.org/project/equinix-docs-mcp-server/). With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run it directly (uv fetches a suitable Python automatically):

```bash
uvx --system-certs equinix-docs-mcp-server
```

`--system-certs` makes uv trust your operating system's certificate store, which you need behind a proxy that inspects TLS. If your package index holds back or blocks recently published releases, uv may pick a version it then can't download. In that case, also pass `--exclude-newer` so uv only considers releases older than a cutoff, for example `uvx --system-certs --exclude-newer "3 days" equinix-docs-mcp-server`, or set `exclude-newer` in your [uv configuration](https://docs.astral.sh/uv/reference/settings/#exclude-newer). The same flags work in the MCP client configurations below.

To run the latest unreleased code from `main` instead, use `uvx --system-certs --from git+https://github.com/equinix-labs/equinix-docs-mcp-server equinix-docs-mcp-server`.

The bundled API/docs configuration ships inside the package, and caches are written to your user cache directory (override with the `EQUINIX_MCP_CACHE_DIR` environment variable). Pass `--config path/to/apis.yaml` to use a custom configuration.

Equivalent alternatives: `pipx run equinix-docs-mcp-server`, or `pip install equinix-docs-mcp-server` (Python 3.13+) followed by `equinix-docs-mcp-server`.

## Adding the server to Claude Code

With credentials in the Equinix CLI config file:

```bash
claude mcp add --transport stdio equinix -- uvx --system-certs equinix-docs-mcp-server
```

Add `--scope project` to share the configuration with the team via a `.mcp.json` file; each person's credentials stay in their own config file.

Without the CLI config file, pass the credentials with `--env`:

```bash
claude mcp add --env EQUINIX_API_CLIENTID=your_client_id \
  --env EQUINIX_API_CLIENTSECRET=your_client_secret \
  --transport stdio equinix \
  -- uvx --system-certs equinix-docs-mcp-server
```

Keep `--env` out of project-scoped configurations so secrets stay out of the committed file. Note the flag ordering: another option (here `--transport stdio`) must sit between the last `--env` and the server name, or the CLI parses the name as another KEY=value pair.

For more details, see the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

## Adding the server to VS Code

With credentials in the Equinix CLI config file, add the server with a single command (the JSON is one server object, with the name inline):

```bash
code --add-mcp '{"name":"equinix","type":"stdio","command":"uvx","args":["--system-certs","equinix-docs-mcp-server"]}'
```

Without the CLI config file, create a `.vscode/mcp.json` in your workspace that prompts for credentials on first use:

```json
{
  "servers": {
    "equinix": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--system-certs",
        "equinix-docs-mcp-server"
      ],
      "env": {
        "EQUINIX_API_CLIENTID": "${input:equinix-client-id}",
        "EQUINIX_API_CLIENTSECRET": "${input:equinix-client-secret}"
      }
    }
  },
  "inputs": [
    {
      "type": "promptString",
      "id": "equinix-client-id",
      "description": "Equinix Client ID",
      "password": true
    },
    {
      "type": "promptString",
      "id": "equinix-client-secret",
      "description": "Equinix Client Secret",
      "password": true
    }
  ]
}
```

For more details, see the [VS Code MCP Server documentation](https://code.visualstudio.com/docs/agent-customization/mcp-servers).

## Configuration

Beyond [credentials](#credentials), these environment variables and flags change how the server talks to the APIs.

### Read-only by default

API tools that can change resources are refused unless writes are allowed. A tool runs when it is read-only: a `GET`, or a `POST` that searches or validates (see [Tool annotations](https://github.com/equinix-labs/equinix-docs-mcp-server#features)). A create, update or delete tool returns an error that names the setting, and no request is sent. The same check applies to `call_tool`, `call_api_filtered` and, with `--tool-catalog full`, to direct calls.

A call with `dryRun: true` runs on tools that take a `dryRun` parameter, such as `fabric_createConnection`, because the API only validates the request. Refused tools still show up in `search_tools` and `get_tool_schema`, so an agent can plan a change and check it with a dry run.

| Variable | Default | Meaning |
|---|---|---|
| `EQUINIX_MCP_ALLOW_WRITES` | unset | Set to `1` to let API tools create, change and delete resources |

With Claude Code, add `--env EQUINIX_MCP_ALLOW_WRITES=1` to the `claude mcp add` command. Workflows have their own setting, `EQUINIX_MCP_ALLOW_WRITE_WORKFLOWS` (see [Workflow Runs](#workflow-runs)).

### API Endpoint

Requests and token requests go to `https://api.equinix.com`. To use another environment, such as a test environment or a mock server, set `EQUINIX_API_ENDPOINT`, as with the Terraform provider:

```bash
export EQUINIX_API_ENDPOINT="https://mockapi.example.com"
```

When `EQUINIX_API_ENDPOINT` is unset, the server uses `equinix_api_endpoint` from the [Equinix CLI config file](#equinix-cli-config-file), as the CLI does, so credentials saved there for another environment go to that environment's host. The environment variable takes priority over the file. Either value must be an `http` or `https` URL.

This replaces the `api.equinix.com` host for every API family and for the token URL (`$EQUINIX_API_ENDPOINT/oauth2/v1/token`). Families served from their own hosts, such as `access.eqix.equinix.com`, keep them. The generated tool catalog and `--export-openrpc` output still document the production URLs.

### API Spec Fetching

The server uses cached API specifications by default for faster startup. Use `--update-specs` to force fetching fresh specs from remote sources.

```bash
equinix-docs-mcp-server --update-specs # --config path/to/custom/config.yaml
```

### Rate Limits, Deprecations and Sunsets

API requests that get HTTP 429 (or 408) are sent again after the wait the `Retry-After` header asks for, or a short backoff without one. A 502, 503 or 504 is retried only for `GET`, `HEAD`, `OPTIONS`, `PUT` and `DELETE`, since a `POST` or `PATCH` may already have been applied. All waits for one request share a small budget, so a tool call doesn't hold up the agent for long. When the budget runs out, the tool error says whether the request was applied and when to retry.

| Variable | Default | Meaning |
|---|---|---|
| `EQUINIX_MCP_RETRY_MAX` | `5` | Retries per request; `0` turns retrying off |
| `EQUINIX_MCP_RETRY_WAIT` | `15` | Seconds all waits for one request may add up to |

When an API response carries `Deprecation` or `Sunset` headers, the tool result gets a notice with the dates and any successor `Link`. The notice is given in full once per API family, and in one line on later calls. An error from an endpoint past its sunset says it appears to be retired. Operations marked `deprecated` in their OpenAPI spec say so in their tool description and have a `deprecated` tag.

### Workflow Runs

Workflow tools (see [Defining Arazzo Workflows](https://github.com/equinix-labs/equinix-docs-mcp-server/blob/main/README.md#defining-arazzo-workflows-experimental)) run in a worker thread, so a long workflow doesn't hold up other tool calls. Their requests behave like the API tools': each gets the server's OAuth token, a 401 fetches a new token and resends once, 429/408 and gateway errors are retried under the same rules and `EQUINIX_MCP_RETRY_*` budget, deprecation notices are added to the result, and each request times out after 30 seconds.

A step that fails, by not meeting its `successCriteria` or by its request failing, makes the tool call an error that names the step. A `retry` failure action waits `retryAfter` seconds and reruns the step up to `retryLimit` times. A whole run has a time limit. Once it passes, no further requests are sent and the error names the step the run stopped at. Requests from earlier steps may already have been applied.

Only read-only workflows are registered by default: every step, including those in `forEach` loops, must call a `GET`, `HEAD` or `OPTIONS` operation, or a `POST` that the API tools also treat as a read (an operationId starting with a verb such as `search` or `get`, or a path ending in `/search` or `/validate`). A workflow with any other step, or with a step whose operation can't be found in its `sourceDescriptions`, is skipped with a warning in the log. Read-only workflow tools are annotated `readOnlyHint: true`.

| Variable | Default | Meaning |
|---|---|---|
| `EQUINIX_MCP_WORKFLOW_TIMEOUT` | `60` | Seconds one workflow run may take; `0` turns the limit off |
| `EQUINIX_MCP_ALLOW_WRITE_WORKFLOWS` | unset | Set to `1` to also register workflows that change resources |

## Available MCP Tools

The server exposes MCP tools for:

1. **API Operations**: Dynamic tools generated per API family from its OpenAPI specification, named `<family>_<operationId>` (e.g. `fabric_searchConnections`, `network-edge_getMetros`). With the default `--tool-catalog search`, these are hidden from `tools/list` and reached through:
   - `search_tools` - Find API tools by natural-language query. Each match is a short entry: name, title, access (read-only, write or destructive), a one-paragraph summary, required parameters with types, optional parameter names, and the number of request examples with the first few names. Results run about 4-6K characters for 15 matches.
   - `get_tool_schema` - Return one tool's full definition, with every parameter's description and examples, and the names of its request examples. Pass `output_schema: true` to include the response schema, for example to write a `call_api_filtered` query. Pass `example` with an example's name, or a word such as `aws`, to get one request payload from the API spec instead of the definition, as arguments for `call_tool`. A word that matches several examples returns their names. The full definition of a large operation can run to hundreds of thousands of characters (`fabric_createConnection`), and one example is usually under 1K.
   - `call_tool` - Execute a discovered tool by name
   - `call_api_filtered` - Run an API tool and return only what a [JMESPath](https://jmespath.org/specification.html) query selects from its response, rendered as YAML. Use it when a full response would be too large, for example `data[].{code: code, name: name}` on `fabric_getMetros`.
   - `whoami` - Return the billing accounts and projects the credentials can use: account numbers, project IDs and the organization ID, to fill `accountNumber` and `projectId` in request payloads. No Equinix API returns the caller's identity, so it combines `bas_searchBillingAccount` and `getprojects_getAllProjects`. It is listed in `tools/list` with the documentation tools.
2. **Documentation**: 
   - `search` - Full-text search documentation using indexed content (OpenAI MCP compatible)
   - `fetch` - Fetch full markdown content of a documentation page by URL (OpenAI MCP compatible)
   - `list_docs` - List documentation pages by product section, optionally filtered by keywords
   - `find_docs` - Find documentation pages by title, section and description, ranked with BM25
3. **Workflows (Arazzo)**:
   - Tools prefixed with `workflow__` run multi-step workflows defined in [Arazzo](https://spec.openapis.org/arazzo/latest.html) files, for example `workflow__list_ne_metros`.
   - `arazzo_list_workflows` and `arazzo_describe_workflow` list the loaded workflows and describe one.

## More

The [README](https://github.com/equinix-labs/equinix-docs-mcp-server#readme) covers adding API specs and overlays, defining Arazzo workflows, building this page locally, and development.
