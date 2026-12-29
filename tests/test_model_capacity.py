"""Offline checks for model capacity, complete replies and chart wiring."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
sys.path.insert(0, str(CHART / "files"))
from elicitation import model_turn
from engineering_api import Handler as EngineeringHandler
from engineering_api import inference
from ollama_chat import chat_options, read_chat
from run_substrate import engineering_delivery, rpc, send_task


def encoded(value):
    return io.BytesIO(json.dumps(value).encode())


MODEL = "qwen2.5-coder:7b"
URL = "http://fixture.invalid"
REQUEST = {"model": MODEL, "messages": [{"role": "user", "content": "Write a patch."}]}
ANSWER = {"model": MODEL, "done": True, "done_reason": "stop",
          "message": {"role": "assistant", "content": '{"check":"ok"}'}}


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("ci", CHART / "files/runtime-ollama.py")
        cls.ci = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, OLLAMA_URL=URL):
            spec.loader.exec_module(cls.ci)

    def test_model_options_override_only_selected_generation_settings(self):
        for options in ({"num_ctx": 65536}, {"num_predict": -1}, {"num_predict": 512},
                        {"num_ctx": 131072, "num_predict": 32768, "seed": 7, "temperature": 0.2}):
            with self.subTest(options=options), patch("engineering_api.urlopen", return_value=encoded(ANSWER)) as call:
                inference({**REQUEST, "options": {**options, "num_gpu": 2}}, MODEL, URL)
                self.assertEqual(json.loads(call.call_args.args[0].data)["options"], {"temperature": 0, **options})
        for options in ([], {"num_predict": False}, {"num_predict": 1.5}, {"num_ctx": -1}, {"num_ctx": 0}):
            with self.subTest(options=options), self.assertRaises((TypeError, ValueError)):
                chat_options(options)

    def test_elicitation_uses_provider_capacity_and_keeps_usage(self):
        answer = {**ANSWER, "prompt_eval_count": 20000, "eval_count": 1800}
        with patch("elicitation.urllib.request.urlopen", return_value=encoded(answer)) as call:
            result, usage = model_turn(URL, MODEL, "Read", {}, {"type": "object"})
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual(payload["options"], {"temperature": 0, "seed": 17})
        self.assertIs(payload["truncate"], False)
        self.assertEqual(result, {"check": "ok"})
        self.assertEqual(usage, {"inputTokens": 20000, "outputTokens": 1800, "model": MODEL})

    def test_parseable_but_partial_replies_are_never_deliveries_or_briefs(self):
        for flags in ({"done_reason": "length"}, {"finish_reason": "length"}, {"done": False},
                      {"truncated": True}, {"model": "different"}, {"error": "failed"},
                      {"message": {"role": "assistant", "content": "  "}},
                      {"message": {"role": "assistant", "content": "{}", "tool_calls": [{}]}}):
            with self.subTest(flags=flags):
                with patch("engineering_api.urlopen", return_value=encoded({**ANSWER, **flags})), self.assertRaises(ValueError):
                    inference(REQUEST, MODEL, URL)
                with patch("elicitation.urllib.request.urlopen", return_value=encoded({**ANSWER, **flags})), \
                        self.assertRaises(ValueError):
                    model_turn(URL, MODEL, "Read", {}, {})
        self.assertEqual(engineering_delivery('{"artifact":"cut', "TASK_STATE_COMPLETED"), ("", ""))
        self.assertEqual(engineering_delivery('{"artifact":"   ","missingInput":""}', "TASK_STATE_COMPLETED"), ("", ""))

    def test_ci_rejects_a_cut_tool_choice_before_signing(self):
        ci = self.ci
        request = {"model": MODEL, "options": {"num_ctx": 32768, "num_predict": 4096},
                   "messages": [{"role": "user", "content": "HybridTeam execution test\nProject record ci-run-4821\n"}],
                   "tools": [{"function": {"name": ci.TOOL, "parameters": {}}}]}
        tags = {"models": [{"name": MODEL, "digest": "dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364"}]}
        choice = {"name": ci.TOOL, "arguments": {"record": ci.RECORD}}
        cut = {**ANSWER, "done_reason": "length", "message": {"role": "assistant", "content": json.dumps(choice)}}
        with patch.object(ci, "KEY") as key, patch.object(ci, "urlopen", side_effect=[encoded(tags), encoded(cut)]) as call:
            with self.assertRaisesRegex(ValueError, "truncated"):
                ci.infer(request)
            key.read_bytes.assert_not_called()
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual(payload["options"], {"temperature": 0, **request["options"]})
        self.assertIs(payload["truncate"], False)
        del request["options"]
        request["messages"].append({"role": "tool", "content": "check=ok"})
        with patch.object(ci, "urlopen", side_effect=[encoded(tags), encoded(ANSWER)]) as call:
            self.assertEqual(ci.infer(request), ANSWER)
        self.assertEqual(json.loads(call.call_args.args[0].data)["options"], {"temperature": 0})

    def test_oversized_requests_are_rejected_before_reading_the_body(self):
        for handler, limit, status in ((EngineeringHandler, 256 * 1024, 502), (self.ci.Handler, 128 * 1024, 413)):
            request = Mock(path="/api/chat", headers={"Content-Length": str(limit + 1)})
            handler.do_POST(request)
            request.rfile.read.assert_not_called()
            self.assertEqual(request.reply.call_args.args[0], status)

    def test_response_read_limits_remain_independent_of_generation(self):
        large = b" " * (1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, "read budget"):
            read_chat(io.BytesIO(large), MODEL)
        with patch("run_substrate.urlopen", return_value=io.BytesIO(large)), self.assertRaisesRegex(ValueError, "read budget"):
            rpc("/mcp", "tools/call", {})

    def test_clipped_poll_requires_a_complete_turn_without_resubmission(self):
        started = {"session": {"id": "s"}, "turn": {"task_id": "t", "state": "TASK_STATE_WORKING"}}
        summary = {"task_id": "t", "state": "TASK_STATE_COMPLETED", "reply": '{"artifact":"ok","missingInput":""}'}
        clipped = {"turns": [{**summary, "clipped": True}]}
        complete = {**summary, "tool_calls": [{"name": "hidden-in-summary"}]}
        for final in ({"turns": [complete]}, clipped, {"turns": [summary], "truncated": True}, {"turns": []}):
            with self.subTest(final=final), patch("run_substrate.time.sleep"), \
                    patch("run_substrate.mcp", side_effect=[started, clipped, final]) as call:
                if final["turns"] == [complete]:
                    self.assertEqual(send_task("kagent/agent", "example", "prompt"), ("s", complete))
                else:
                    with self.assertRaisesRegex(ValueError, "complete execution turn"):
                        send_task("kagent/agent", "example", "prompt")
                self.assertEqual([c.args[0] for c in call.call_args_list], ["create_session", "get_session", "get_session"])

    def test_chart_delivers_the_shared_protocol_without_fixed_model_limits(self):
        manifest = subprocess.check_output(["helm", "template", "example", str(CHART), "--set", "workflow.enabled=true",
                                            "--show-only", "templates/workflow.yaml"])
        objects = {(obj["kind"], obj["metadata"]["name"]): obj for obj in yaml.safe_load_all(manifest) if obj}
        for name in ("hybridteam-ci-ollama", "hybridteam-engineering-ollama", "example-workflow"):
            data = objects["ConfigMap", name]["data"]
            self.assertEqual(data["ollama_chat.py"], (CHART / "files/ollama_chat.py").read_text())
            if name != "example-workflow":
                options = objects["ModelConfig", name]["spec"]["ollama"].get("options", {})
                self.assertFalse({"num_ctx", "num_predict"}.intersection(options))

    def test_catalog_schema_scopes_the_inline_byte_limit_to_skill_text(self):
        crd = yaml.safe_load((CHART / "crds/catalogentries.yaml").read_text())
        spec = crd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]["spec"]
        settings = spec["properties"]["settings"]
        self.assertEqual(settings["maxProperties"], 64)
        self.assertEqual(settings["additionalProperties"], {"type": "string", "maxLength": 262144})
        self.assertEqual(spec["properties"]["description"]["maxLength"], 4096)
        rules = " ".join(rule["rule"] for rule in spec["x-kubernetes-validations"])
        self.assertIn("self.category == 'Skill' && k in ['guidance', 'instructions']", rules)
        self.assertIn("size(self.settings[k]) <= 4096", rules)
        self.assertIn("size(bytes(self.settings[k])) <= 262144", rules)
