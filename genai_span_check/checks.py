from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from . import rules
from .model import Span, Unknown, show


class Finding(NamedTuple):
    severity: str
    code: str
    label: str
    reason: str


class Report(NamedTuple):
    spans: int
    tools: int
    with_arguments: int
    with_results: int
    findings: List[Finding]


def is_tool_span(span: Span) -> bool:
    return span.attrs.get(rules.OPERATION) == rules.EXECUTE_TOOL


def tool_name(span: Span) -> Optional[str]:
    value = span.attrs.get(rules.TOOL_NAME)
    return value if isinstance(value, str) and value != "" else None


def label(span: Span) -> str:
    return "span " + show(span.span_id if span.span_id != "" else "#%d" % (span.index + 1))


def shape_findings(spans: List[Span]) -> List[Finding]:
    found: List[Finding] = []
    for span in spans:
        if not is_tool_span(span):
            continue
        name = tool_name(span)
        if name is None:
            found.append(Finding("error", "missing-tool-name", label(span), "an execute_tool span has no gen_ai.tool.name"))
        elif not span.name.startswith(rules.EXECUTE_TOOL + " " + name):
            found.append(Finding("info", "span-name", label(span), 'the span name "%s" should start with "execute_tool %s"' % (show(span.name), show(name))))
        if span.kind != rules.KIND_INTERNAL:
            found.append(Finding("info", "span-kind", label(span), "the span kind should be INTERNAL (1), got %d" % span.kind))
        if span.status == rules.STATUS_ERROR and rules.ERROR_TYPE not in span.attrs:
            found.append(Finding("error", "missing-error-type", label(span), "the status code is ERROR but there is no error.type attribute"))
    return found


def old_name_findings(spans: List[Span]) -> List[Finding]:
    found: List[Finding] = []
    for span in spans:
        for key in span.attrs:
            if key in rules.OLD_NAMES:
                new, source = rules.OLD_NAMES[key]
                found.append(Finding("error", "old-name", label(span), "attribute %s was renamed; use %s (%s)" % (key, new, source)))
    return found


def shown(value: Any) -> str:
    return "<unreadable value>" if isinstance(value, Unknown) else show(repr(value), 60)


def repeat_findings(spans: List[Span], limit: int, show_values: bool) -> List[Finding]:
    groups: Dict[Tuple[str, str], List[Span]] = {}
    for span in spans:
        if is_tool_span(span):
            groups.setdefault((span.trace, span.parent), []).append(span)
    found: List[Finding] = []
    for (trace, parent), members in groups.items():
        ordered = sorted(members, key=lambda s: s.start)
        run: List[Span] = []
        runs: List[List[Span]] = []
        for span in ordered:
            args = span.attrs.get(rules.ARGUMENTS)
            usable = tool_name(span) is not None and rules.ARGUMENTS in span.attrs and not isinstance(args, Unknown)
            same = bool(run) and usable and tool_name(span) == tool_name(run[0]) and args == run[0].attrs.get(rules.ARGUMENTS)
            if same:
                run.append(span)
                continue
            runs.append(run)
            run = [span] if usable else []
        runs.append(run)
        for chosen in runs:
            if len(chosen) >= limit:
                ids = ", ".join(show(s.span_id) for s in chosen[:rules.MAX_IDS_LISTED])
                more = "" if len(chosen) <= rules.MAX_IDS_LISTED else ", ..."
                reason = "tool %s was called %d times in a row with equal arguments under parent %s (spans %s%s)" % (show(tool_name(chosen[0]) or ""), len(chosen), show(parent) or "none", ids, more)
                if show_values:
                    reason += "; arguments: " + shown(chosen[0].attrs.get(rules.ARGUMENTS))
                found.append(Finding("error", "repeat-calls", "trace " + show(trace), reason))
    return found


def run_checks(spans: List[Span], limit: int, show_values: bool) -> Report:
    tools = [s for s in spans if is_tool_span(s)]
    with_args = sum(1 for s in tools if rules.ARGUMENTS in s.attrs)
    with_results = sum(1 for s in tools if rules.RESULT in s.attrs)
    found = shape_findings(spans) + old_name_findings(spans)
    if with_args > 0:
        found += repeat_findings(spans, limit, show_values)
    return Report(len(spans), len(tools), with_args, with_results, found)


def has_errors(report: Report) -> bool:
    return any(f.severity == "error" for f in report.findings)


def render(report: Report) -> str:
    lines = ["spans: %d, execute_tool spans: %d" % (report.spans, report.tools),
             "tool arguments captured: %d of %d" % (report.with_arguments, report.tools),
             "tool results captured: %d of %d" % (report.with_results, report.tools)]
    if report.with_arguments > 0 or report.with_results > 0:
        lines.append(rules.SENSITIVE_TEXT)
    if report.with_arguments == 0 and report.tools > 0:
        lines.append(rules.NO_CONTENT_TEXT)
    for f in report.findings:
        lines.append("finding: %s %s %s: %s" % (f.severity, f.code, f.label, f.reason))
    errors = sum(1 for f in report.findings if f.severity == "error")
    lines.append("findings: %d errors, %d information" % (errors, len(report.findings) - errors))
    lines.append(rules.NOTE)
    return "".join(x + chr(10) for x in lines)
