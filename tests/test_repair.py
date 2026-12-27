"""Offline tests. The HTTP client and environment use fixtures only."""

import difflib
import io
import json
import os
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch

from ci import repair


NAME = repair.FILES[0]
ORIGINAL = {n: "def fast_mode():\n    return False\n" for n in repair.FILES}
SAMPLE = {"edits": [{"path": NAME, "before": "    return False", "after": "    return True"}]}
SETTINGS = ("https://bridge.invalid/v1/", "fixture-auth", "fixture-model", "fixture-depth")


class Response(io.BytesIO):
    def __init__(self, text, status=200, kind="application/json"):
        super().__init__(text.encode())
        self.status = status
        self.kind = kind

    def getheader(self, key, default):
        return self.kind if key == "Content-Type" else default


def diff(name):
    return "".join(difflib.unified_diff(
        ORIGINAL[name].splitlines(True), ORIGINAL[name].replace("False", "True").splitlines(True),
        "a/" + name, "b/" + name,
    ))


class RepairTest(unittest.TestCase):
    def test_exact_hunks_and_missing_hunks(self):
        other = repair.FILES[1]
        reference = diff(other) + diff(NAME).replace("False", "unmatched_text")
        partial, missing = repair.replay(ORIGINAL, reference)
        self.assertEqual([entry[0] for entry in missing], [NAME])
        excerpts = {n: repair.snippets(s) for n, s in partial.items()}
        actual = repair.render(ORIGINAL, partial, excerpts, SAMPLE)
        self.assertEqual(actual, diff(NAME) + diff(other))

    def test_reject_scope_escape_and_invalid_edits(self):
        excerpts = {name: [text] for name, text in ORIGINAL.items()}
        item = SAMPLE["edits"][0]
        for edits in (
            [dict(item, path="../ci/repair.py")], [dict(item, path=".github/workflows/build.yml")],
            [dict(item, command="bad")], [dict(item, before="nonexistent")],
            [dict(item, after="new\rline")], [dict(item, after="\x00")],
            [dict(item, after="z" * 17000)], [item, item], [item, dict(item, before="False")],
        ):
            with self.assertRaises(ValueError):
                repair.render(ORIGINAL, ORIGINAL, excerpts, {"edits": edits})
        with self.assertRaises(ValueError):
            repair.render(ORIGINAL, ORIGINAL, {NAME: []}, SAMPLE)
        ambiguous = {NAME: ORIGINAL[NAME] * 2}
        with self.assertRaises(ValueError):
            repair.render(ORIGINAL, ambiguous, excerpts, SAMPLE)

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_responses_json_and_tls(self, factory):
        conn = factory.return_value
        message = {"type": "message", "content": [{"type": "output_text", "text": json.dumps(SAMPLE)}]}
        conn.getresponse.return_value = Response(json.dumps({"status": "completed", "output": [message]}))
        self.assertEqual(repair.request("fixture", *SETTINGS, stream=False), SAMPLE)
        conn.request.assert_called_once()
        self.assertEqual(factory.call_args.kwargs["timeout"], 480)
        self.assertEqual(factory.call_args.args, ("bridge.invalid", 443))
        self.assertEqual(factory.call_args.kwargs["context"].verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(conn.request.call_args.args, ("POST", "/v1/responses"))
        body = json.loads(conn.request.call_args.kwargs["body"])
        self.assertIs(body["stream"], False)
        self.assertEqual(conn.request.call_args.kwargs["headers"]["Accept"], "application/json")
        self.assertFalse(body["store"])
        self.assertEqual(body["reasoning"]["effort"], SETTINGS[3])
        self.assertEqual(body["model"], SETTINGS[2])
        self.assertNotIn(SETTINGS[1], json.dumps(body))
        conn.close.assert_called_once()

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_no_redirect_or_insecure_request(self, factory):
        conn = factory.return_value
        conn.getresponse.return_value = Response("ignored", status=307)
        with self.assertRaises(ValueError):
            repair.request("fixture", *SETTINGS)
        conn.request.assert_called_once()
        for base in ("http://bridge.invalid", "https://name@bridge.invalid", "https://bridge.invalid?q=1"):
            with self.assertRaises(ValueError):
                repair.request("fixture", base, *SETTINGS[1:])
        factory.assert_called_once()

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_http_failures_never_retried(self, factory):
        for status in (401, 429, 503):
            with self.subTest(status=status):
                factory.reset_mock()
                conn = factory.return_value
                conn.getresponse.return_value = Response("fixture failure", status=status)
                with self.assertRaises(ValueError):
                    repair.request("fixture", *SETTINGS)
                factory.assert_called_once()
                conn.request.assert_called_once()
                conn.close.assert_called_once()

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_stream_must_complete(self, factory):
        conn = factory.return_value
        parts = ["event: response.output_text.delta\r\ndata: " + json.dumps(
            {"type": "response.output_text.delta", "delta": s}
        ) + "\r\n\r\n" for s in (json.dumps(SAMPLE)[:10], json.dumps(SAMPLE)[10:])]
        for ending in ("", "data: [DONE]\n\n", 'data: {"type":"response.failed"}\n\n',
                       'data: {"type":"response.completed","response":{}}\n\n'):
            conn.getresponse.return_value = Response("".join(parts) + ending, kind="text/event-stream")
            with self.assertRaises(ValueError):
                repair.request("fixture", *SETTINGS)
        parts.append('data: {"type":"response.completed","response":{"status":"completed"}}\n\n')
        conn.getresponse.return_value = Response("".join(parts), kind="text/event-stream; charset=utf-8")
        self.assertEqual(repair.request("fixture", *SETTINGS), SAMPLE)

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_reject_error_and_ambiguous_completed_json(self, factory):
        conn = factory.return_value
        content = [{"type": "output_text", "text": json.dumps(SAMPLE)}]
        good = {"status": "completed", "output": [{"type": "message", "content": content}]}
        for bad in (
            dict(good, status="incomplete"), dict(good, incomplete_details={}), dict(good, error={}),
            {"output_text": json.dumps(SAMPLE)},
            dict(good, output=good["output"] + [{"type": "function_call"}]),
            dict(good, output=good["output"] + good["output"]),
            dict(good, output=[{"type": "message", "content": content + [{"type": "refusal"}]}]),
            dict(good, output_text="ambiguous"),
        ):
            conn.getresponse.return_value = Response(json.dumps(bad))
            with self.assertRaises(ValueError):
                repair.request("fixture", *SETTINGS)
        for bad in ('{"status":"failed",' + json.dumps(good)[1:],
                    json.dumps(dict(good, output_text=json.dumps(SAMPLE)), allow_nan=False)[:-1] + ',"x":NaN}',
                    json.dumps({"status": "completed", "output_text": '{"edits":[],"edits":[]}'}),
                    json.dumps({"status": "completed", "output_text": 'prefix {"edits":[]}'})):
            conn.getresponse.return_value = Response(bad)
            with self.assertRaises(ValueError):
                repair.request("fixture", *SETTINGS)
        conn.getresponse.return_value = Response(json.dumps(good), kind="text/plain")
        with self.assertRaises(ValueError):
            repair.request("fixture", *SETTINGS)

    def test_stream_rejects_refusal_inconsistent_text_and_error_after_completion(self):
        def event(kind, **kw):
            return "data: " + json.dumps({"type": kind, **kw}) + "\n\n"
        text = json.dumps(SAMPLE)
        delta = event("response.output_text.delta", delta=text)
        terminal = event("response.completed", response={"status": "completed"})
        for invalid in (
            delta + event("response.refusal.delta", delta="no") + terminal,
            delta + event("response.output_text.done", text="ambiguous") + terminal,
            delta + event("response.completed", response={"status": "completed", "output_text": "ambiguous"}),
            delta + terminal + event("error"),
            delta + terminal.rstrip("\n"),
        ):
            with self.assertRaises(ValueError):
                repair.answer(Response(invalid, kind="text/event-stream"))
        self.assertEqual(repair.answer(Response(delta + terminal + "data: [DONE]\n\n",
                                                kind="text/event-stream")), text)

    def test_large_final_event_needs_a_complete_line_within_stream_budget(self):
        value = json.dumps(SAMPLE)
        message = {"type": "message", "content": [{"type": "output_text", "text": value}]}
        reasoning = {"type": "reasoning", "encrypted_content": "x" * (270 * 1024)}
        event = {"type": "response.completed",
                 "response": {"status": "completed", "output": [reasoning, message]}}
        frame = "event: response.completed\ndata: " + json.dumps(event) + "\n\n"

        def read(stream):
            return repair.answer(Response(stream, kind="text/event-stream"))

        self.assertEqual(read(frame + "data: [DONE]\n\n"), value)
        for partial in (frame[:-1], frame[:-2], frame[:260 * 1024]):
            with self.assertRaises(ValueError):
                read(partial)
        with patch.object(repair, "RESPONSE_LIMIT", len(frame) + 1):
            self.assertEqual(read(frame), value)
            with self.assertRaises(repair.ServiceError):
                read('data: {"type":"keepalive"}\n\n' + frame)

    def test_response_size(self):
        with patch.object(repair, "RESPONSE_LIMIT", 12):
            for kind in ("text/event-stream", "application/json"):
                with self.assertRaises(ValueError):
                    repair.answer(Response("x" * 13, kind=kind))

    @patch("ci.repair.request")
    def test_cli_never_writes_outside_candidate(self, ask):
        ask.return_value = SAMPLE
        settings = dict(zip(("SUB2API_" + name for name in (
            "BASE_URL", "API_KEY", "MODEL", "REASONING_EFFORT")), SETTINGS))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, settings, clear=True):
            root = Path(tmp)
            for name, data in ORIGINAL.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data)
            log, output, previous = (root / name for name in ("failure.txt", "candidate.patch", "first.patch"))
            previous.write_text(diff(repair.FILES[1]))
            log.write_text("AssertionError: mismatch\nAuthorization: Bearer fixture-auth\n")
            with patch("sys.argv", [
                "repair.py", "--source", str(root), "--diagnostics", str(log),
                "--output", str(output), "--previous", str(previous),
            ]):
                repair.main()
                self.assertEqual(output.read_text(), diff(NAME) + previous.read_text())
                self.assertIs(ask.call_args.kwargs.get("stream"), False)
                self.assertEqual(json.loads(ask.call_args.args[0])["diagnostics"], "AssertionError: mismatch")
                with self.assertRaises(ValueError):
                    repair.main()
                ask.assert_called_once()
                output.unlink()
                ask.return_value = {"edits": [dict(SAMPLE["edits"][0], after=SETTINGS[1])]}
                with self.assertRaises(ValueError):
                    repair.main()
                self.assertFalse(output.exists())
                for name in repair.FILES:
                    self.assertEqual((root / name).read_text(), ORIGINAL[name])
                (root / NAME).unlink()
                (root / NAME).symlink_to(log)
                with self.assertRaises(ValueError):
                    repair.main()


if __name__ == "__main__":
    unittest.main()
