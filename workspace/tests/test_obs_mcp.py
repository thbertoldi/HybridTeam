"""Public OBS tool contract with synthetic job history and no network."""

import json
import unittest
from unittest.mock import Mock, patch

import httpx
from hybridteam_workspace import obs_mcp

TARGET = {
    "project": "openSUSE:Factory",
    "package": "bash",
    "repository": "standard",
    "architecture": "x86_64",
    "sourceRevision": "a" * 32,
}
NAME = "read_obs_build_result"
REQUEST = {"name": NAME, "arguments": TARGET}
XML = {"content-type": "application/xml; charset=utf-8"}
ENTRY = (
    f'<jobhist package="bash" rev="210" srcmd5="{TARGET["sourceRevision"]}" '
    'code="succeeded" bcnt="2" endtime="1795024327" workerid="omit-worker" '
    'uri="https://worker.invalid/" hostarch="aarch64" reason="omit-reason"/>'
)


def history(entries=ENTRY):
    return f"<jobhistlist>{entries}</jobhistlist>".encode()


def unpack(result):
    (block,) = result["content"]
    if block["type"] != "text":
        raise AssertionError("Expected one JSON text block")
    return json.loads(block["text"])


class BuildResultTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.grant = Mock(return_value=True)
        self.response = httpx.Response(200, content=history(), headers=XML)
        self.transport = httpx.MockTransport(self.fetch)

    def fetch(self, request):
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def call(self, params=REQUEST):
        return obs_mcp.call_tool(params, authorize=self.grant, transport=self.transport)

    def unknown(self, result, reason):
        self.assertTrue(result["isError"])
        self.assertEqual(unpack(result), {"status": "unknown", "reason": reason})

    def test_only_one_get_and_minimal_receipt(self):
        (tool,) = obs_mcp.tools_list()["tools"]
        self.assertEqual(tool["name"], NAME)
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertEqual(set(tool["inputSchema"]["required"]), set(TARGET))
        self.assertFalse(tool["inputSchema"]["additionalProperties"])
        with patch(
            "os.environ",
            {"HTTPS_PROXY": "http://proxy.invalid", "RANCHER_API_TOKEN": "omit"},
        ):
            result = self.call()
        self.grant.assert_called_once_with(NAME, TARGET, tool)
        (request,) = self.requests
        self.assertEqual(request.method, "GET")
        self.assertEqual(
            str(request.url),
            "https://api.opensuse.org/public/build/openSUSE:Factory/standard/x86_64/_jobhistory?package=bash&limit=2",
        )
        self.assertEqual(request.content, b"")
        self.assertFalse(
            {"authorization", "proxy-authorization", "cookie"} & set(request.headers)
        )
        self.assertFalse(result["isError"])
        self.assertEqual(
            unpack(result),
            {
                "target": TARGET,
                "status": "succeeded",
                "finishedAtUnix": 1795024327,
                "evidence": "finished_job",
            },
        )

    def test_scope_and_arguments_checked_before_io(self):
        bad = [
            None,
            {},
            {"name": NAME},
            {**REQUEST, "endpoint": "https://other.invalid"},
            {**REQUEST, "name": "submit"},
            {"name": NAME, "arguments": []},
        ]
        for change in [
            {"project": "SUSE:Maintenance"},
            {"project": "openSUSE:Factory:Staging"},
            {"project": "openSUSE:Factory\n"},
            {"package": "bash/other"},
            {"package": "bash:flavor"},
            {"architecture": ".."},
            {"architecture": "x86_64?cmd=submit"},
            {"repository": "%2F"},
            {"repository": "."},
            {"repository": True},
            {"package": "x" * 129},
            {"sourceRevision": None},
            {"sourceRevision": "a" * 31},
            {"sourceRevision": "A" * 32},
            {"sourceRevision": "a" * 32 + "\n"},
            {"uri": "https://example.invalid/"},
            {"credential": "omit"},
        ]:
            bad.append({"name": NAME, "arguments": {**TARGET, **change}})
        for params in bad:
            with self.subTest(params=params):
                self.unknown(self.call(params), "invalid_request")
        self.grant.assert_not_called()
        self.assertFalse(self.requests)

    def test_deny_missing_stale_or_faulty_grants_and_recheck_on_replay(self):
        self.unknown(obs_mcp.call_tool(REQUEST, transport=self.transport), "denied")
        for value in [False, None, 1, "yes"]:
            self.grant.return_value = value
            self.unknown(self.call(), "denied")
        self.grant.side_effect = RuntimeError("omit")
        self.unknown(self.call(), "denied")
        self.assertFalse(self.requests)
        self.grant.side_effect = [True, False]
        self.assertFalse(self.call()["isError"])
        self.unknown(self.call(), "denied")
        self.assertEqual(len(self.requests), 1)

    def test_argument_and_descriptor_snapshots_do_not_alias(self):
        def authorize(_name, arguments, descriptor):
            arguments["repository"] = "rewrite"
            descriptor["inputSchema"]["properties"]["project"]["enum"].clear()
            return True

        initial = obs_mcp.tools_list()
        self.grant.side_effect = authorize
        self.assertEqual(unpack(self.call())["target"]["repository"], "standard")
        self.assertEqual(obs_mcp.tools_list(), initial)
        self.assertIn("/standard/", self.requests[0].url.path)

    def test_choose_max_returned_finish_time_and_never_substitute_an_old_success(self):
        previous = ENTRY.replace("1795024327", "1795024300")
        for code in ("failed", "unchanged"):
            self.response = httpx.Response(
                200,
                headers={"content-type": "text/xml"},
                content=history(ENTRY.replace("succeeded", code) + previous),
            )
            result = self.call()
            self.assertFalse(result["isError"])
            self.assertEqual(unpack(result)["status"], code)
        stale = ENTRY.replace("a" * 32, "b" * 32)
        self.response = httpx.Response(
            200, headers=XML, content=history(previous + stale)
        )
        self.unknown(self.call(), "revision_mismatch")

    def test_ambiguous_rows_or_invalid_xml_have_no_verdict(self):
        for body in [
            history(""),
            history(ENTRY * 2),
            history(ENTRY * 3),
            history(ENTRY.replace("bash", "other")),
            history(ENTRY.replace('package="bash"', 'arch="arm" package="bash"')),
            history(ENTRY.replace('endtime="1795024327"', 'endtime="-1"')),
            history(ENTRY.replace("srcmd5", "verifymd5")),
            history(ENTRY.replace("succeeded", "building")),
            history().replace(b"<jobhistlist>", b'<jobhistlist project="other">'),
            history().replace(b"<jobhistlist>", b"<jobhistlist>ignored"),
            b"<!DOCTYPE jobhistlist>" + history(),
            b"<jobhistlist>",
            b"\0",
            b"\xff",
        ]:
            with self.subTest(body=body):
                self.response = httpx.Response(200, headers=XML, content=body)
                self.unknown(self.call(), "unverified_history")

    def test_no_redirect_retry_or_error_body_echo(self):
        for response in [
            httpx.Response(302, headers={"Location": "https://other.invalid/"}),
            httpx.Response(403, text="omit"),
            httpx.Response(503, text="omit"),
            httpx.Response(
                200, headers={"content-type": "text/html"}, content=history()
            ),
            httpx.Response(
                200, headers=XML, content=history() + b" " * obs_mcp.MAX_BYTES
            ),
            httpx.ReadTimeout("omit"),
        ]:
            self.response = response
            self.requests.clear()
            self.unknown(self.call(), "unavailable")
            self.assertEqual(len(self.requests), 1)
