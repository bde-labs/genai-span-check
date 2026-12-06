import json
import math
import re
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from . import rules

_JSON_NUMBER_RE = re.compile(r"\A-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)


class Unknown:
    """A value in a form this tool does not read; it never equals anything else."""


class Span(NamedTuple):
    index: int
    trace: str
    span_id: str
    parent: str
    name: str
    kind: int
    status: int
    start: int
    attrs: Dict[str, Any]


def show(text: str, limit: int = 40) -> str:
    out = "".join(c if " " <= c <= "~" else "?" for c in text)
    return out if len(out) <= limit else out[:limit] + "..."


def int_text(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        body = value[1:] if value.startswith("-") else value
        if body.isdigit() and body.isascii():
            return int(value)
    return None


def double_value(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            num = float(value)
        except OverflowError:
            return None
    elif isinstance(value, str):
        if _JSON_NUMBER_RE.match(value) is None:
            return None
        try:
            num = float(value)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(num):
        return None
    return 0.0 if num == 0 else num


def value_of(raw: Any) -> Any:
    """Turn an OTLP/JSON AnyValue into a comparable Python value."""
    if not isinstance(raw, dict):
        return Unknown()
    if isinstance(raw.get("stringValue"), str):
        return raw["stringValue"]
    if "intValue" in raw and int_text(raw["intValue"]) is not None:
        return int_text(raw["intValue"])
    if isinstance(raw.get("boolValue"), bool):
        return ("bool", raw["boolValue"])
    if "doubleValue" in raw:
        number = double_value(raw["doubleValue"])
        if number is not None:
            return ("double", number)
    inner = raw.get("kvlistValue")
    if isinstance(inner, dict) and isinstance(inner.get("values", []), list):
        return {str(e.get("key")): value_of(e.get("value")) for e in inner.get("values", []) if isinstance(e, dict)}
    inner = raw.get("arrayValue")
    if isinstance(inner, dict) and isinstance(inner.get("values", []), list):
        return [value_of(e) for e in inner.get("values", [])]
    return Unknown()


def enum_of(raw: Any, names: Dict[str, int]) -> int:
    number = int_text(raw)
    if number is not None:
        return number
    if isinstance(raw, str):
        return names.get(raw, -1)
    return 0


def text_of(raw: Any) -> str:
    return raw if isinstance(raw, str) else ""


def load_spans(blob: bytes) -> Tuple[Optional[List[Span]], Optional[str]]:
    """Return (spans in document order, None) or (None, reason)."""
    if len(blob) > rules.MAX_BYTES:
        return None, "input is too large (limit is %d bytes)" % rules.MAX_BYTES
    try:
        doc = json.loads(blob.decode("utf-8"), parse_float=str)
    except (ValueError, RecursionError):
        return None, "unrecognized-input: not JSON"
    if not isinstance(doc, dict) or not isinstance(doc.get("resourceSpans"), list):
        return None, "unrecognized-input: no resourceSpans list"
    spans: List[Span] = []
    for r, resource in enumerate(doc["resourceSpans"]):
        scopes = resource.get("scopeSpans", []) if isinstance(resource, dict) else None
        if not isinstance(scopes, list):
            return None, "unrecognized-input: resourceSpans[%d].scopeSpans is not a list" % r
        for s, scope in enumerate(scopes):
            items = scope.get("spans", []) if isinstance(scope, dict) else None
            if not isinstance(items, list):
                return None, "unrecognized-input: resourceSpans[%d].scopeSpans[%d].spans is not a list" % (r, s)
            for p, item in enumerate(items):
                where = "resourceSpans[%d].scopeSpans[%d].spans[%d]" % (r, s, p)
                if not isinstance(item, dict):
                    return None, "unrecognized-input: %s is not an object" % where
                attrs: Dict[str, Any] = {}
                listed = item.get("attributes", [])
                if not isinstance(listed, list):
                    return None, "unrecognized-input: %s.attributes is not a list" % where
                for entry in listed:
                    if not isinstance(entry, dict) or not isinstance(entry.get("key"), str):
                        return None, "unrecognized-input: %s.attributes has an entry without a string key" % where
                    attrs.setdefault(entry["key"], value_of(entry.get("value")))
                status = item.get("status")
                code = enum_of(status.get("code"), rules.STATUS_NAMES) if isinstance(status, dict) else 0
                start = int_text(item.get("startTimeUnixNano"))
                spans.append(Span(len(spans), text_of(item.get("traceId")), text_of(item.get("spanId")), text_of(item.get("parentSpanId")),
                                  text_of(item.get("name")), enum_of(item.get("kind"), rules.KIND_NAMES), code, start or 0, attrs))
    return spans, None
