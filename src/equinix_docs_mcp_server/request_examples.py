"""Named request-body examples from OpenAPI specs.

The Equinix specs carry dozens of known-good request payloads per operation
(createConnection has 77), but FastMCP drops them when it builds tools. An
agent would have to read the full input schema, which can run to hundreds of
thousands of characters, to build a valid payload. This module pulls the
examples out of the spec, keeps them by tool name, and resolves a name or a
word such as "aws" to one payload.
"""

from typing import Any

_REF_PREFIX = "#/"


def _deref(spec: dict[str, Any], node: Any) -> Any:
    """Follow a local ``$ref`` (``#/components/...``) within ``spec``, if any."""
    seen: set[str] = set()
    while isinstance(node, dict) and isinstance(node.get("$ref"), str):
        ref = node["$ref"]
        if not ref.startswith(_REF_PREFIX) or ref in seen:
            return None
        seen.add(ref)
        target: Any = spec
        for part in ref[len(_REF_PREFIX) :].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return None
            target = target[part]
        node = target
    return node


def _media_examples(spec: dict[str, Any], media: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    examples = media.get("examples")
    if isinstance(examples, dict):
        for name, entry in examples.items():
            entry = _deref(spec, entry)
            if isinstance(entry, dict) and "value" in entry:
                found[str(name)] = entry["value"]
    if "example" in media and "example" not in found:
        found["example"] = media["example"]
    return found


def named_request_examples(
    spec: dict[str, Any], path: str, method: str
) -> dict[str, Any]:
    """Return ``{name: payload}`` for the request body examples of one operation.

    Never raises: a missing operation or an unexpected shape gives ``{}``.
    """
    try:
        operation = spec["paths"][path][method.lower()]
        body = _deref(spec, operation.get("requestBody"))
        content = body.get("content") if isinstance(body, dict) else None
        if not isinstance(content, dict):
            return {}
        found: dict[str, Any] = {}
        for media in content.values():
            if isinstance(media, dict):
                for name, value in _media_examples(spec, media).items():
                    found.setdefault(name, value)
        return found
    except (KeyError, TypeError, AttributeError):
        return {}


def _normalise(text: str) -> str:
    out = text.lower()
    for char in "-_ ":
        out = out.replace(char, "")
    return out


class RequestExampleIndex:
    """Request examples by tool name, with lookup by name or by word."""

    def __init__(self) -> None:
        self._examples: dict[str, dict[str, Any]] = {}

    def add(self, tool_name: str, examples: dict[str, Any]) -> None:
        """Store a tool's examples. Empty input is ignored."""
        if examples:
            self._examples[tool_name] = dict(examples)

    def names(self, tool_name: str) -> list[str]:
        """The tool's example names, in spec order."""
        return list(self._examples.get(tool_name, {}))

    def payload(self, tool_name: str, name: str) -> Any:
        """The payload stored under ``name``."""
        return self._examples[tool_name][name]

    def resolve(self, tool_name: str, query: str) -> tuple[str | None, list[str]]:
        """Match ``query`` to one example name.

        Returns ``(name, candidates)``. ``name`` is ``None`` when the query
        matches several names (``candidates`` lists them) or none (all names).
        """
        names = self.names(tool_name)
        lowered = query.strip().lower()
        for name in names:
            if name.lower() == lowered:
                return name, [name]
        needle = _normalise(query)
        hits = [n for n in names if needle in _normalise(n)]
        if len(hits) == 1:
            return hits[0], hits
        if hits:
            return None, hits
        return None, names


def example_arguments(
    payload: Any, parameters: dict[str, Any]
) -> dict[str, Any] | None:
    """Turn a request payload into the tool's call arguments, if they line up.

    FastMCP flattens a JSON-object request body into one tool argument per
    property, and exposes any other body (such as a JSON Patch array) as the
    single argument ``body``. Returns ``None`` when neither fits, for example
    when a flattened name collided with a path or query parameter and was
    renamed.
    """
    properties = parameters.get("properties")
    if not isinstance(properties, dict):
        return None
    if isinstance(payload, dict) and all(key in properties for key in payload):
        return payload
    if "body" in properties:
        return {"body": payload}
    return None
