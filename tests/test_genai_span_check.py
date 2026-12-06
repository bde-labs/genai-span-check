import contextlib
import io
import json
import os
import sys
import unittest
from typing import Any, Dict, List, Optional, Tuple, Union

from genai_span_check import rules
from genai_span_check.checks import Report, run_checks
from genai_span_check.cli import main
from genai_span_check.model import Unknown, load_spans, value_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def text(key: str, value: str) -> Dict[str, Any]:
    return {"key": key, "value": {"stringValue": value}}


def args(*pairs: Tuple[str, str]) -> Dict[str, Any]:
    return {"key": rules.ARGUMENTS, "value": {"kvlistValue": {"values": [text(k, v) for k, v in pairs]}}}


def span(sid: str, attrs: List[Dict[str, Any]], name: str = "", kind: int = 1, parent: str = "p1", start: int = 0, status: Any = None,
         trace: str = "t1") -> Dict[str, Any]:
    out: Dict[str, Any] = {"traceId": trace, "spanId": sid, "parentSpanId": parent, "name": name, "kind": kind, "startTimeUnixNano": str(start), "attributes": attrs}
    if status is not None:
        out["status"] = {"code": status}
    return out


def tool(sid: str, name: str = "read", extra: Optional[List[Dict[str, Any]]] = None, **kw: Any) -> Dict[str, Any]:
    attrs = [text(rules.OPERATION, "execute_tool"), text(rules.TOOL_NAME, name)] + (extra or [])
    return span(sid, attrs, kw.pop("span_name", "execute_tool " + name), **kw)


def doc(*spans: Dict[str, Any]) -> bytes:
    return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]}).encode("ascii")


def report(*spans: Dict[str, Any], limit: int = 5) -> Report:
    loaded, problem = load_spans(doc(*spans))
    assert loaded is not None, problem
    return run_checks(loaded, limit, False)


def codes(*spans: Dict[str, Any], limit: int = 5) -> List[str]:
    return [f.code for f in report(*spans, limit=limit).findings]


def run(argv: List[str], stdin: Optional[Union[str, bytes]] = None) -> List[object]:
    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdin
    if stdin is not None:
        raw = stdin if isinstance(stdin, bytes) else stdin.encode("ascii")
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="ascii")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
    finally:
        sys.stdin = saved
    return [code, out.getvalue(), err.getvalue()]


def sample(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


class SpanTests(unittest.TestCase):
    def test_value_forms(self) -> None:
        self.assertEqual(value_of({"stringValue": "a"}), "a")
        self.assertEqual(value_of({"intValue": "12"}), 12)
        self.assertEqual(value_of({"intValue": -3}), -3)
        self.assertEqual(value_of({"boolValue": True}), ("bool", True))
        self.assertNotEqual(value_of({"boolValue": True}), value_of({"intValue": 1}))
        self.assertEqual(value_of({"doubleValue": "1.5"}), ("double", 1.5))
        self.assertEqual(value_of({"doubleValue": 1}), value_of({"doubleValue": "1.0"}))
        self.assertEqual(value_of({"doubleValue": "1.00"}), value_of({"doubleValue": "1e0"}))
        self.assertEqual(value_of({"doubleValue": "-0.0"}), value_of({"doubleValue": 0}))
        self.assertNotEqual(value_of({"doubleValue": 1}), value_of({"intValue": 1}))
        self.assertNotEqual(value_of({"doubleValue": "1.0"}), value_of({"stringValue": "1.0"}))
        self.assertNotEqual(value_of({"doubleValue": 1}), value_of({"boolValue": True}))
        self.assertEqual(value_of({"arrayValue": {"values": [{"stringValue": "x"}]}}), ["x"])
        both = {"kvlistValue": {"values": [{"key": "a", "value": {"intValue": "1"}}, {"key": "b", "value": {"stringValue": "z"}}]}}
        self.assertEqual(value_of(both), {"a": 1, "b": "z"})
        for odd in (
            {"bytesValue": "AA=="},
            {"intValue": "1x"},
            {"intValue": "--5"},
            {"doubleValue": True},
            {"doubleValue": "NaN"},
            {"doubleValue": "Infinity"},
            {"doubleValue": "1e400"},
            {"doubleValue": "abc"},
            {"doubleValue": "+1"},
            {"doubleValue": "01"},
            {"doubleValue": "-01"},
            {"doubleValue": ".5"},
            {"doubleValue": "1."},
            {"doubleValue": "1_0"},
            {"doubleValue": " 1"},
            {"doubleValue": "1\n"},
            {"doubleValue": "\u0661"},
            "text",
            None,
            {},
        ):
            self.assertIsInstance(value_of(odd), Unknown)
        self.assertNotEqual(value_of({}), value_of({}))

    def test_execute_tool_errors(self) -> None:
        self.assertEqual(codes(span("a", [text(rules.OPERATION, "execute_tool")], "execute_tool")), ["missing-tool-name"])
        self.assertEqual(codes(span("a", [text(rules.OPERATION, "execute_tool"), text(rules.TOOL_NAME, "")])), ["missing-tool-name"])
        self.assertEqual(codes(tool("a", status=2)), ["missing-error-type"])
        self.assertEqual(codes(tool("a", status="STATUS_CODE_ERROR")), ["missing-error-type"])
        self.assertEqual(codes(tool("a", status=2, extra=[text("error.type", "timeout")])), [])
        self.assertEqual(codes(tool("a", status=1)), [])
        self.assertEqual(codes(tool("a")), [])

    def test_name_and_kind_are_information_only(self) -> None:
        self.assertEqual(codes(tool("a", span_name="execute_tool read file")), [])
        self.assertEqual(codes(tool("a", span_name="run read")), ["span-name"])
        self.assertEqual(codes(tool("a", kind=3)), ["span-kind"])
        self.assertEqual(codes(tool("a", kind="SPAN_KIND_INTERNAL")), [])
        self.assertEqual(codes(tool("a", kind="SPAN_KIND_CLIENT")), ["span-kind"])
        self.assertEqual(codes(tool("a", span_name="x", kind=0)), ["span-name", "span-kind"])
        self.assertEqual(run(["-"], doc(tool("a", span_name="x", kind=3)))[0], 0)

    def test_other_spans_are_ignored_by_tool_checks(self) -> None:
        chat = span("a", [text(rules.OPERATION, "chat")], "chat m", 3, status=2)
        self.assertEqual(codes(chat), [])
        self.assertEqual(report(chat).tools, 0)

    def test_content_capture_counts_and_messages(self) -> None:
        both = tool("a", extra=[args(("k", "v")), text(rules.RESULT, "r")])
        only_result = tool("b", extra=[text(rules.RESULT, "r")])
        rep = report(both, only_result, tool("c"))
        self.assertEqual((rep.spans, rep.tools, rep.with_arguments, rep.with_results), (3, 3, 1, 2))
        code, out, err = run(["-"], doc(both, only_result, tool("c")))
        self.assertIn("tool arguments captured: 1 of 3" + chr(10), out)
        self.assertIn(rules.SENSITIVE_TEXT + chr(10), out)
        self.assertNotIn(rules.NO_CONTENT_TEXT, out)
        out = str(run(["-"], doc(tool("a"), tool("b")))[1])
        self.assertIn(rules.NO_CONTENT_TEXT + chr(10), out)
        self.assertNotIn(rules.SENSITIVE_TEXT, out)
        out = str(run(["-"], doc(only_result))[1])
        self.assertIn(rules.SENSITIVE_TEXT, out)
        self.assertIn(rules.NO_CONTENT_TEXT, out)
        out = str(run(["-"], doc(span("z", [])))[1])
        self.assertNotIn(rules.NO_CONTENT_TEXT, out)

    def test_values_are_shown_only_with_show_values(self) -> None:
        spans = [tool("s%d" % i, extra=[args(("path", "secret.txt"))], start=i) for i in range(5)]
        plain = str(run(["-"], doc(*spans))[1])
        self.assertIn("repeat-calls", plain)
        self.assertNotIn("secret.txt", plain)
        shown = str(run(["--show-values", "-"], doc(*spans))[1])
        self.assertIn("arguments: {'path': 'secret.txt'}", shown)

    def test_old_name_table(self) -> None:
        self.assertEqual(len(rules.OLD_NAMES), 4)
        for old, (new, source) in rules.OLD_NAMES.items():
            found = report(span("a", [text(old, "x")], "chat m", 3)).findings
            self.assertEqual([f.code for f in found], ["old-name"], old)
            self.assertIn("use " + new + " (" + source + ")", found[0].reason)
        self.assertEqual(codes(span("a", [text("gen_ai.agent.name", "x")])), [])
        self.assertIn(rules.COMMIT, rules.NOTE)

    def test_repeat_calls_threshold(self) -> None:
        same = [tool("s%d" % i, extra=[args(("k", "v"))], start=i) for i in range(5)]
        self.assertEqual(codes(*same), ["repeat-calls"])
        self.assertEqual(codes(*same[:4]), [])
        self.assertEqual(codes(*same[:4], limit=4), ["repeat-calls"])
        self.assertEqual(codes(*same[:2], limit=2), ["repeat-calls"])
        found = report(*same).findings[0]
        self.assertIn("called 5 times in a row", found.reason)
        self.assertIn("s0, s1, s2, s3, s4", found.reason)
        long = [tool("l%d" % i, extra=[args(("k", "v"))], start=i) for i in range(7)]
        self.assertIn("l4, ...)", report(*long).findings[0].reason)

    def test_repeat_calls_break_conditions(self) -> None:
        def make(n: int, tag: str = "a", base: int = 0, **kw: Any) -> List[Dict[str, Any]]:
            return [tool("%s%d" % (tag, i), extra=[args(("k", "v"))], start=base + i, **kw) for i in range(n)]
        mixed = make(3) + [tool("x", extra=[args(("k", "other"))], start=3)] + make(2, "b", 4)
        self.assertEqual(codes(*mixed, limit=3), ["repeat-calls"])
        other_tool = make(2) + [tool("y", "write", extra=[args(("k", "v"))], start=2)] + make(2, "c", 3)
        self.assertEqual(codes(*other_tool, limit=3), [])
        self.assertEqual(codes(*make(3, parent="p1"), *make(3, "b", parent="p2"), limit=4), [])
        self.assertEqual(codes(*make(3, trace="t1"), *make(3, "b", trace="t2"), limit=4), [])
        missing = make(2) + [tool("n", start=2)] + make(2, "d", 3)
        self.assertEqual(codes(*missing, limit=3), [])
        late = [tool("z%d" % i, extra=[args(("k", "v"))], start=10 - i) for i in range(3)]
        self.assertEqual(report(*late, limit=3).findings[0].reason.count("z"), 3)
        first = tool("f1", extra=[{"key": rules.ARGUMENTS, "value": {"kvlistValue": {"values": [text("a", "1"), text("b", "2")]}}}], start=1)
        second = tool("f2", extra=[{"key": rules.ARGUMENTS, "value": {"kvlistValue": {"values": [text("b", "2"), text("a", "1")]}}}], start=2)
        self.assertEqual(codes(first, second, limit=2), ["repeat-calls"])
        as_text = tool("g1", extra=[text(rules.ARGUMENTS, "{}")], start=1)
        as_map = tool("g2", extra=[{"key": rules.ARGUMENTS, "value": {"kvlistValue": {"values": []}}}], start=2)
        self.assertEqual(codes(as_text, as_map, limit=2), [])
        # Equal doubles in different JSON numeric forms (1, 1.0, 1e0) trigger repeat-calls.
        alt_tokens = ["1", "1.0", "1.00", "1e0", "1.0"]
        raw_spans = []
        for i, tok in enumerate(alt_tokens):
            raw_spans.append(
                '{"traceId":"t1","spanId":"d%d","parentSpanId":"p1","name":"execute_tool read","kind":1,'
                '"startTimeUnixNano":"%d","attributes":['
                '{"key":"gen_ai.operation.name","value":{"stringValue":"execute_tool"}},'
                '{"key":"gen_ai.tool.name","value":{"stringValue":"read"}},'
                '{"key":"gen_ai.tool.call.arguments","value":{"kvlistValue":{"values":['
                '{"key":"limit","value":{"doubleValue":%s}}]}}}]}' % (i, i, tok)
            )
        raw_doc = ('{"resourceSpans":[{"scopeSpans":[{"spans":[%s]}]}]}' % ",".join(raw_spans)).encode("ascii")
        loaded, problem = load_spans(raw_doc)
        self.assertIsNone(problem)
        assert loaded is not None
        self.assertEqual([f.code for f in run_checks(loaded, 5, False).findings], ["repeat-calls"])
        # Malformed quoted doubleValue spellings stay unreadable and do not trigger repeat-calls.
        bad_tokens = ["1", '"+1"', "1.0", '"01"', "1e0"]
        bad_spans = []
        for i, tok in enumerate(bad_tokens):
            bad_spans.append(
                '{"traceId":"t1","spanId":"b%d","parentSpanId":"p1","name":"execute_tool read","kind":1,'
                '"startTimeUnixNano":"%d","attributes":['
                '{"key":"gen_ai.operation.name","value":{"stringValue":"execute_tool"}},'
                '{"key":"gen_ai.tool.name","value":{"stringValue":"read"}},'
                '{"key":"gen_ai.tool.call.arguments","value":{"kvlistValue":{"values":['
                '{"key":"limit","value":{"doubleValue":%s}}]}}}]}' % (i, i, tok)
            )
        bad_doc = ('{"resourceSpans":[{"scopeSpans":[{"spans":[%s]}]}]}' % ",".join(bad_spans)).encode("ascii")
        loaded_bad, bad_problem = load_spans(bad_doc)
        self.assertIsNone(bad_problem)
        assert loaded_bad is not None
        self.assertEqual([f.code for f in run_checks(loaded_bad, 5, False).findings], [])

    def test_repeat_calls_need_captured_arguments(self) -> None:
        plain = [tool("s%d" % i, start=i) for i in range(8)]
        self.assertEqual(codes(*plain), [])
        self.assertEqual(report(*plain).with_arguments, 0)

    def test_unrecognized_input_exits_two(self) -> None:
        want = [2, "", "error: -: unrecognized-input: not JSON" + chr(10)]
        self.assertEqual(run(["-"], "not json"), want)
        self.assertEqual(run(["-"], ""), want)
        self.assertEqual(run(["-"], "[" * 100000), want)
        bad = [2, "", "error: -: unrecognized-input: no resourceSpans list" + chr(10)]
        for body in ("{}", "[]", '{"resourceSpans": 1}', '{"resourceSpans": null}'):
            self.assertEqual(run(["-"], body), bad, body)
        for body in ('{"resourceSpans": [1]}', '{"resourceSpans": [{"scopeSpans": [1]}]}', '{"resourceSpans": [{"scopeSpans": [{"spans": [1]}]}]}',
                     '{"resourceSpans": [{"scopeSpans": [{"spans": [{"attributes": [{}]}]}]}]}', '{"resourceSpans": [{"scopeSpans": {}}]}'):
            code, out, err = run(["-"], body)
            self.assertEqual([code, out], [2, ""], body)
            self.assertTrue(err.startswith("error: -: unrecognized-input: resourceSpans[0]"), body)
        self.assertEqual(run(["-"], '{"resourceSpans": []}')[0], 0)

    def test_usage_and_file_errors_exit_two(self) -> None:
        usage = rules.USAGE + chr(10)
        for argv in ([], ["--show-values"], ["a", "b"], ["--bogus", "-"], [""], ["--max-repeat", "-"], ["--max-repeat", "1", "-"], ["--max-repeat", "x", "-"],
                     ["--max-repeat", "1001", "-"], ["--max-repeat", "3", "--max-repeat", "4", "-"], ["--show-values", "--show-values", "-"]):
            self.assertEqual(run(argv, "{}"), [2, "", usage], argv)
        self.assertEqual(run(["missing.json"]), [2, "", "error: missing.json: cannot read the file" + chr(10)])
        self.assertEqual(run(["-"], bytes(rules.MAX_BYTES + 1)), [2, "", "error: -: input is too large (limit is 1000000 bytes)" + chr(10)])
        self.assertEqual(run(["--max-repeat", "2", "--show-values", "-"], '{"resourceSpans": []}')[0], 0)

    def test_samples_outputs_and_exit_codes(self) -> None:
        code, out, err = run([sample("clean.json")])
        self.assertEqual([code, err], [0, ""])
        self.assertIn("findings: 0 errors, 0 information" + chr(10), out)
        self.assertEqual(run([sample("no_content.json")])[0], 0)
        code, out, err = run([sample("problems.json")])
        self.assertEqual(code, 1)
        self.assertIn("findings: 6 errors, 2 information" + chr(10), out)
        code, out, err = run([sample("repeats.json")])
        self.assertEqual(code, 1)
        self.assertIn("called 5 times in a row", out)
        self.assertEqual(run(["--max-repeat", "6", sample("repeats.json")])[0], 0)
        self.assertEqual(run([sample("not_otlp.json")])[0], 2)


if __name__ == "__main__":
    unittest.main()
