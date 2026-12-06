from typing import Dict, Tuple

MAX_BYTES = 1000000
USAGE = "error: expected [--max-repeat N] [--show-values] TRACE_FILE|-"
DEFAULT_REPEAT = 5
MIN_REPEAT = 2
MAX_REPEAT = 1000
MAX_IDS_LISTED = 5

COMMIT = "81b5d438519f868a186bff088d9de24aefdb2f6b"
OPERATION = "gen_ai.operation.name"
EXECUTE_TOOL = "execute_tool"
TOOL_NAME = "gen_ai.tool.name"
ARGUMENTS = "gen_ai.tool.call.arguments"
RESULT = "gen_ai.tool.call.result"
ERROR_TYPE = "error.type"
KIND_INTERNAL = 1
STATUS_ERROR = 2

KIND_NAMES: Dict[str, int] = {
    "SPAN_KIND_UNSPECIFIED": 0, "SPAN_KIND_INTERNAL": 1, "SPAN_KIND_SERVER": 2,
    "SPAN_KIND_CLIENT": 3, "SPAN_KIND_PRODUCER": 4, "SPAN_KIND_CONSUMER": 5,
}
STATUS_NAMES: Dict[str, int] = {"STATUS_CODE_UNSET": 0, "STATUS_CODE_OK": 1, "STATUS_CODE_ERROR": 2}

# attribute name -> (replacement, where the rename is recorded in semantic-conventions-genai at COMMIT)
OLD_NAMES: Dict[str, Tuple[str, str]] = {
    "gen_ai.usage.cache_creation.input_tokens": ("gen_ai.usage.cache_write.input_tokens", "CHANGELOG.md v0.1.0"),
    "gen_ai.workflow.name": ("gen_ai.agent.name", "CHANGELOG.md v0.1.0"),
    "openai.request.service_tier": ("gen_ai.request.service_tier", "changelog.d pull request 718"),
    "openai.response.service_tier": ("gen_ai.response.service_tier", "changelog.d pull request 718"),
}

NO_CONTENT_TEXT = "no tool arguments captured; the default content setting is NO_CONTENT, so repeat-call checks cannot run"
SENSITIVE_TEXT = "warning: tool arguments or results are present; the values may hold sensitive data"
NOTE = "note: checked against a fixed list from semantic-conventions-genai at commit " + COMMIT + "; every item read is marked Development and can change; this is not a conformance test suite; no arguments captured is not no loops"
