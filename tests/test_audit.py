"""Offline coverage for the independent reviewer and candidate-bound gate."""

import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ci import audit, repair


class AuditTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.desktop = "docker.io/nousresearch/hermes-agent:v1.0.8-desktop@sha256:" + "a" * 64
        self.revision = "b" * 40
        self.candidate = self.root / "candidate"
        image = self.root / "image"
        image.mkdir()
        self.candidate.mkdir()
        self.original = self.root / "original"
        sums = []
        for name in repair.FILES:
            path = self.original / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = b"def model_supports_fast_mode(model):\n    return False\n"
            path.write_bytes(data)
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
        self.reference = (
            f"--- a/{repair.FILES[0]}\n+++ b/{repair.FILES[0]}\n@@ -1,2 +1,2 @@\n"
            " def model_supports_fast_mode(model):\n-    return False\n+    return bool(model)\n"
        )
        (image / "test_tiers.py").write_text("test fixture\n")
        (image / "tiers.patch").write_text(self.reference)
        (self.candidate / "tiers.patch").write_text(self.reference)
        for lock in ("before.sha256", "after.sha256"):
            (self.candidate / lock).write_text("".join(sums))
        self.digest = audit.fingerprint(self.candidate)
        self.output = self.root / "output"
        self.approved = {"decision": "approve", "candidate_sha256": self.digest, "issues": []}
        values = {
            "RUNNER_TEMP": str(self.root), "GITHUB_OUTPUT": str(self.output),
            "DESKTOP": self.desktop, "GITHUB_SHA": self.revision,
            "SUB2API_BASE_URL": "https://bridge.invalid/v1", "SUB2API_API_KEY": "fixture-auth",
            "SUB2API_MODEL": "fixture-model", "SUB2API_REASONING_EFFORT": "fixture-effort",
        }
        context = patch.dict(os.environ, values, clear=True)
        context.start()
        self.addCleanup(context.stop)

    def test_review_sees_codex_header_and_daybreak_but_repair_scope_is_unchanged(self):
        name = "agent/codex_service_tiers.py"
        header = '"""Account-scoped speed and Daybreak metadata.\nOld tier wording.\n"""\n'
        body = '\n' * 45 + 'service_tiers = []\n' + '\n' * 45 + 'def apply_daybreak(): pass\n'
        source = header + body
        patch_text = (f"--- a/{name}\n+++ b/{name}\n@@ -1,3 +1,3 @@\n"
                      ' """Account-scoped speed and Daybreak metadata.\n-Old tier wording.\n'
                      '+New tier wording.\n """\n')
        parts = audit.review_excerpts({name: source}, patch_text)[name]
        self.assertIn(header, "".join(parts))
        self.assertIn("def apply_daybreak", "".join(parts))
        self.assertNotIn("daybreak", "".join(repair.snippets(source)).lower())

    @patch("ci.repair.request")
    def test_missing_original_hunk_blocks_review_before_request(self, request):
        name = repair.FILES[0]
        path = self.original / name
        old = path.read_bytes()
        text = b"# Unrelated\n" + b"\n" * 45 + old
        path.write_bytes(text)
        sums = self.candidate / "before.sha256"
        sums.write_text(sums.read_text().replace(hashlib.sha256(old).hexdigest(), hashlib.sha256(text).hexdigest()))
        (self.candidate / "tiers.patch").write_text(
            f"--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-# Unrelated\n+# Changed\n")
        with self.assertRaises(ValueError):
            audit.main(self.root)
        request.assert_not_called()
        self.assertFalse(self.output.exists())

    @patch("ci.repair.request")
    def test_explicit_independent_approval_on_unchanged_or_repaired_patch(self, request):
        request.return_value = self.approved.copy()
        audit.main(self.root)
        self.assertEqual(self.output.read_text(), f"approved={self.digest}\n")
        call = request.call_args
        self.assertEqual(call.kwargs["instructions"], audit.INSTRUCTIONS)
        self.assertNotEqual(call.kwargs["instructions"], repair.INSTRUCTIONS)
        data = json.loads(call.args[0])
        self.assertEqual(data["reference_patch"], "Identical to candidate_patch.")
        self.assertEqual(data["candidate_patch"], self.reference)
        self.assertEqual(data["main_revision"], self.revision)
        self.assertEqual(data["official_desktop"], self.desktop)
        self.assertIn("model_supports_fast_mode", data["upstream_speed_context"][repair.FILES[0]][0])
        self.assertNotIn("fixture-auth", call.args[0])
        self.output.unlink()
        modified = self.reference.replace("bool(model)", "bool(str(model or '').strip())")
        (self.candidate / "tiers.patch").write_text(modified)
        repaired_digest = audit.fingerprint(self.candidate)
        request.return_value = dict(self.approved, candidate_sha256=repaired_digest)
        audit.main(self.root)
        self.assertEqual(self.output.read_text(), f"approved={repaired_digest}\n")
        data = json.loads(request.call_args.args[0])
        self.assertEqual(data["reference_patch"], self.reference)
        self.assertEqual(data["candidate_patch"], modified)

    @patch("ci.repair.request")
    def test_unclean_verdict_and_service_failure_never_create_approval(self, request):
        for bad in (None, [], "approve", {"decision": "approve"}, dict(self.approved, decision="reject"),
                    dict(self.approved, issues=""), dict(self.approved, issues=["problem"]),
                    dict(self.approved, candidate_sha256="0" * 64), dict(self.approved, extra=True)):
            request.return_value = bad
            with self.assertRaises(ValueError):
                audit.main(self.root)
            self.assertFalse(self.output.exists())
        request.reset_mock()
        request.side_effect = TimeoutError("fixture service outage")
        with self.assertRaises(TimeoutError):
            audit.main(self.root)
        request.assert_called_once()
        self.assertFalse(self.output.exists())

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_review_requests_one_complete_json_response(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "application/json; charset=utf-8"
        response.read.return_value = json.dumps({
            "status": "completed", "output": [
                {"type": "reasoning", "status": "completed"},
                {"type": "message", "role": "assistant", "status": "completed",
                 "content": [{"type": "output_text", "text": json.dumps(self.approved)}]},
            ],
        }).encode()
        audit.main(self.root)
        self.assertEqual(self.output.read_text(), f"approved={self.digest}\n")
        connection.return_value.request.assert_called_once()
        call = connection.return_value.request.call_args
        body = json.loads(call.kwargs["body"])
        self.assertIs(body["stream"], False)
        self.assertIs(body["store"], False)
        self.assertEqual(body["instructions"], audit.INSTRUCTIONS)
        self.assertEqual(call.kwargs["headers"]["Accept"], "application/json")
        self.assertEqual(json.loads(body["input"][0]["content"][0]["text"])["candidate_sha256"], self.digest)
        response.read.assert_called_once_with(repair.RESPONSE_LIMIT + 1)

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_single_json_review_still_fails_closed(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        valid = {"status": "completed", "output_text": json.dumps(self.approved)}
        for data in (
            json.dumps(valid).encode()[:-1],
            json.dumps(dict(valid, status="incomplete")).encode(),
            json.dumps(dict(valid, error={"code": "upstream_error"})).encode(),
            json.dumps(dict(valid, output_text=json.dumps(dict(self.approved, decision="reject")))).encode(),
            json.dumps(dict(valid, output_text=json.dumps(dict(self.approved, candidate_sha256="0" * 64)))).encode(),
            json.dumps(dict(valid, output=[{"type": "message", "content": [{"type": "refusal"}]}])).encode(),
            json.dumps(valid).encode() + b" " * repair.RESPONSE_LIMIT,
        ):
            with self.subTest(length=len(data)):
                connection.return_value.request.reset_mock()
                response.read.return_value = data
                with self.assertRaises(ValueError):
                    audit.main(self.root)
                connection.return_value.request.assert_called_once()
                self.assertFalse(self.output.exists())

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_review_errors_are_categorized_without_disclosing_service_data(self, connection):
        for status, kind, data, category in (
            (503, "text/plain", "fixture-auth", "HTTP 503"),
            (200, "application/json", '{"status":"failed","error":{"code":"insufficient_quota"}}',
             "service rate or quota limit"),
            (200, "text/event-stream", 'data: {"type":"error","message":"fixture-auth"}\n\n',
             "service reported a failed or incomplete response"),
            (200, "text/event-stream", 'data: {"type":"fixture-auth"}\n\n',
             "unexpected event type"),
            (200, "text/event-stream", "data: [DONE]\n\n", "DONE without response.completed"),
            (200, "application/json", '{"status":"completed","output_text":"fixture-auth"}',
             "completed output is not strict JSON"),
        ):
            with self.subTest(category=category), patch("sys.stderr", new_callable=io.StringIO) as log:
                connection.reset_mock()
                response = connection.return_value.getresponse.return_value
                response.status = status
                response.getheader.return_value = kind
                response.read.return_value = data.encode()
                response.readline.side_effect = data.encode().splitlines(keepends=True) + [b""]
                with self.assertRaises(repair.ServiceError):
                    audit.main(self.root)
                self.assertEqual(log.getvalue(), f"Review service failure: {category}\n")
                connection.return_value.request.assert_called_once()
                connection.return_value.close.assert_called_once()
                self.assertFalse(self.output.exists())

    def test_transport_error_messages_do_not_reach_review_logs(self):
        for error in (TimeoutError, OSError, ValueError, repair.ServiceError):
            self.assertNotIn("fixture-auth", repair.failure_category(error("fixture-auth")))

    @patch("ci.repair.http.client.HTTPSConnection")
    def test_keepalive_cannot_approve_a_candidate_or_hide_a_bad_stream(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "text/event-stream"
        heartbeat = 'data: {"type":"keepalive","sequence_number":3}\n\n'
        named = "event: keepalive\n" + heartbeat

        def completed(value):
            data = {"type": "response.completed",
                    "response": {"status": "completed", "output_text": json.dumps(value)}}
            return "event: response.completed\ndata: " + json.dumps(data) + "\n\n"

        good = completed(self.approved)
        for bad in (
            named, heartbeat + "data: [DONE]\n\n", good + named,
            "event: response.completed\n" + heartbeat + good,
            "event: keepalive\n" + good.split("\n", 1)[1],
            named.replace('"sequence_number":3', '"error":"failed"') + good,
            named.replace('"sequence_number":3', '"delta":"text"') + good,
            named.replace(':3}', ':true}') + good, named.replace(':3}', ':-1}') + good,
            named + 'data: {"type":"response.refusal.delta"}\n\n' + good,
            named + completed(dict(self.approved, decision="reject")),
            named + completed(dict(self.approved, candidate_sha256="0" * 64)),
        ):
            with self.subTest(bad=bad):
                response.readline.side_effect = bad.encode().splitlines(keepends=True) + [b""]
                with self.assertRaises(ValueError):
                    audit.main(self.root)
                self.assertFalse(self.output.exists())
        stream = named + heartbeat + good + "data: [DONE]\n\n"
        response.readline.side_effect = stream.encode().splitlines(keepends=True) + [b""]
        audit.main(self.root)
        self.assertEqual(self.output.read_text(), f"approved={self.digest}\n")

    @patch("ci.repair.request")
    def test_reject_changed_or_wrong_sources(self, request):
        def change_candidate(*args, **kwargs):
            (self.candidate / "after.sha256").write_text("modified after review")
            return self.approved
        request.side_effect = change_candidate
        with self.assertRaises(ValueError):
            audit.main(self.root)
        self.assertFalse(self.output.exists())
        request.reset_mock()
        origin = self.original / repair.FILES[0]
        origin.write_text("changed\n")
        with self.assertRaises(ValueError):
            audit.main(self.root)
        request.assert_not_called()
        self.assertFalse(self.output.exists())

    @patch("ci.repair.request")
    def test_source_containing_private_service_is_rejected_before_request(self, request):
        name = repair.FILES[0]
        path = self.original / name
        current = path.read_bytes()
        updated = current + b"# https://bridge.invalid/v1\n"
        path.write_bytes(updated)
        lock = self.candidate / "before.sha256"
        lock.write_text(lock.read_text().replace(hashlib.sha256(current).hexdigest(),
                                                hashlib.sha256(updated).hexdigest()))
        with self.assertRaises(ValueError):
            audit.main(self.root)
        request.assert_not_called()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
