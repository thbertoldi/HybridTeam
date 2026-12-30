"""Verify the sealed task worker and its authenticated exchange without a listener or cluster."""

import base64
import hashlib
import io
import json
import os
import socket
import ssl
import sys
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import agent_protocol as protocol
from lab.followup_cluster import Cluster

from lab import agent_execution, agent_package, pilot_documents

if __package__:
    from . import test_pilot_documents as docs
else:
    import test_pilot_documents as docs


def exchange(client, server, studio, worker=protocol.perform, *, hostname=protocol.HOST):
    """Keep both results. TLS 1.3 can report a rejected client after its local handshake returns."""
    def peer(context, endpoint, host, operation):
        endpoint.settimeout(3)
        with (context.wrap_socket(endpoint, server_side=host is None, server_hostname=host) as secured,
              secured.makefile("rwb") as stream):
            return operation(protocol.Channel(stream))

    local, remote = socket.socketpair(socket.AF_UNIX)
    with local, remote, ThreadPoolExecutor(max_workers=2) as pool:
        pod = pool.submit(peer, server, remote, None, worker)
        operator = pool.submit(peer, client, local, hostname, studio)
    return operator, pod


class AgentProtocol(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("No local CLI")))
        self.enterContext(patch.object(Cluster, "connect", side_effect=AssertionError("No cluster")))
        self.enterContext(patch.dict(sys.modules, {"pilot_documents": pilot_documents}))
        self.cluster = Cluster("lab", "tasks", "https://api.invalid", Path("/unused/ca"), Path("/unused/token"),
                               "unused", "c" * 64, "", 30)
        self.target = agent_execution.destination(self.cluster, {})
        self.job = pilot_documents.prepare(docs.task(), {**docs.SCOPE, "kubernetes": self.target}, None)
        self.job.task["spec"]["action"] = "run"
        self.job.task["status"].update(phase="Running", executionId=docs.EXECUTION, startedAt="start")

    def test_only_pinned_worker_modules_and_ephemeral_server_identity_reach_the_pod(self):
        environment = {"HOME": "/synthetic/home", "KUBECONFIG": "/synthetic/kubeconfig",
                       "OPENAI_API_KEY": "synthetic-private-token", "CODEX_HOME": "/synthetic/codex"}
        expected = self.target["workerSha256"]
        with patch.object(os, "environ", environment):
            client, parts, command = agent_package.prepare(60, expected)
        identity = base64.b64decode(parts.pop("identity"), validate=True)
        server = json.loads(identity)
        self.assertEqual(set(server), {"key", "certificate", "ca"})
        self.assertEqual(server["ca"], client["ca"])
        self.assertNotEqual(server["key"], client["key"])
        self.assertEqual(command[:5], ["/usr/bin/python", "-I", "-B", "-S", "-c"])
        self.assertEqual(command[-3:], [str(len(parts)), expected, "60"])
        self.assertEqual(sorted(parts), [f"part-{n:06d}" for n in range(len(parts))])
        code = b"".join(base64.b64decode(parts[k], validate=True) for k in sorted(parts))
        self.assertEqual(hashlib.sha256(code).hexdigest(), expected)
        with zipfile.ZipFile(io.BytesIO(code)) as archive:
            self.assertCountEqual(archive.namelist(), [
                "agent_protocol.py", "codex_exec.py", "codex_check.py", "codex_work.py",
                "codex_delivery.py", "pilot_documents.py",
            ])
        sent = code + identity + json.dumps(command).encode()
        self.assertEqual(sent.count(b"BEGIN PRIVATE KEY"), 1)
        for local in (*environment.values(), str(agent_package.ROOT), client["key"], client["certificate"]):
            self.assertFalse(local.encode() in sent or json.dumps(local).encode() in sent)
        with self.assertRaisesRegex(ValueError, "Agent changed"):
            agent_package.prepare(60, "0" * 64)

    def test_document_round_trip_uses_the_pinned_model_and_worker(self):
        client, parts, _ = agent_package.prepare(60, self.target["workerSha256"])
        server = json.loads(base64.b64decode(parts["identity"]))
        dispatcher = agent_execution.Dispatcher(self.cluster, self.job, docs.EXECUTION, Mock(), Mock())
        usage = {"inputTokens": 100, "outputTokens": 30}
        with patch.object(agent_execution.codex_exec, "execute", return_value=(docs.PROPOSAL, usage)) as execute:
            operator, pod = exchange(protocol.tls(client, server=False), protocol.tls(server, server=True),
                                     lambda channel: dispatcher.exchange(channel, Mock()))
        message = operator.result()
        pod.result()
        execute.assert_called_once_with(self.job.prompt, docs.SCOPE["model"], docs.SCOPE["effort"],
                                        output_schema=pilot_documents.SCHEMA, timeout=300)
        self.assertEqual((message["op"], message["phase"], message["execution"]),
                         ("complete", "Succeeded", docs.EXECUTION))
        self.assertEqual(json.loads(message["artifact"]), docs.PROPOSAL)
        self.assertEqual(message["run"]["usage"], usage)
        name = dispatcher.name("agent")
        dispatcher.checkpoint({"version": "agent", "name": name, "uid": "job-id", "serviceAccount": name,
                               "pod": name + "-abcde", "podUID": "pod-id", "imageID": self.target["image"],
                               "started": "start", "finished": "end", "cleaned": True})
        run = {**message["run"], "kubernetes": dispatcher.receipt()}
        protocol.validate_receipt(dispatcher.plan, run, document=True)
        run["kubernetes"]["workerSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "receipt"):
            protocol.validate_receipt(dispatcher.plan, run, document=True)

    def test_last_moment_revocation_records_no_call(self):
        verify = Mock(side_effect=PermissionError("Revoked"))
        report = Mock()
        dispatcher = agent_execution.Dispatcher(self.cluster, self.job, docs.EXECUTION, verify, report)
        with patch.object(agent_execution.codex_exec, "execute") as cli:
            with self.assertRaisesRegex(PermissionError, "Revoked"):
                dispatcher.invoke({"op": "model", "model": docs.SCOPE["model"], "effort": docs.SCOPE["effort"],
                                   "schema": protocol.digest(pilot_documents.SCHEMA),
                                   "prompt": protocol.digest(self.job.prompt), "timeout": 300})
            cli.assert_not_called()
        self.assertIs(report.call_args.args[0]["kubernetes"]["modelAttempted"], False)
        self.assertIs(dispatcher.attempted, False)

    def test_reject_swapped_jobs_wrong_hostname_missing_client_and_wrong_peer_role(self):
        client, server = agent_package.identities(60)
        other, _ = agent_package.identities(60)
        pod = protocol.tls(server, server=True)
        self.assertEqual(pod.minimum_version, ssl.TLSVersion.TLSv1_3)

        def handshake(studio, hostname=protocol.HOST):
            return exchange(studio, pod, lambda c: c.receive(), lambda c: c.send(True), hostname=hostname)

        for identity, hostname in ((other, protocol.HOST), (client, "another.invalid")):
            operator, _ = handshake(protocol.tls(identity, server=False), hostname)
            self.assertIsInstance(operator.exception(), ssl.SSLCertVerificationError)
        anonymous = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        anonymous.load_verify_locations(cadata=server["ca"])
        # Trust this server in all three cases, so only the worker's client checks can reject the exchange.
        foreign = protocol.tls({**other, "ca": server["ca"]}, server=False)
        for context in (anonymous, foreign, protocol.tls(server, server=False)):
            _, worker = handshake(context)
            self.assertIsInstance(worker.exception(), ssl.SSLError)

    def test_incomplete_oversized_and_non_json_frames_are_rejected(self):
        for frame in (b"", b"short", bytes(8), (128 * 1024 * 1024 + 1).to_bytes(8),
                      (5).to_bytes(8) + b"{}", (1).to_bytes(8) + b"{"):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                protocol.Channel(io.BytesIO(frame)).receive()

    def test_non_finite_json_numbers_are_refused_in_both_directions(self):
        for value in (b"NaN", b"Infinity", b"-Infinity"):
            payload = b'{"value":' + value + b"}"
            with self.subTest(value=value), self.assertRaises(ValueError):
                protocol.Channel(io.BytesIO(len(payload).to_bytes(8) + payload)).receive()
            with self.assertRaises(ValueError):
                protocol.Channel(io.BytesIO()).send({"value": float(value)})

    def test_invalid_first_frame_stops_the_worker_before_the_next_task(self):
        client, server = agent_package.identities(60)

        def invalid(channel):
            channel.stream.write(bytes(8))
            channel.send({"task": self.job.task, "source": "", "test": "", "dependencies": None})

        with patch.object(pilot_documents, "work") as deliver:
            operator, pod = exchange(protocol.tls(client, server=False), protocol.tls(server, server=True), invalid)
        operator.result()
        with self.assertRaisesRegex(ValueError, "Invalid agent frame"):
            pod.result()
        deliver.assert_not_called()

    def test_the_confirmed_task_uid_and_completion_acknowledgement_are_required(self):
        request = {"task": self.job.task, "source": "", "test": "", "dependencies": None}
        channel = Mock()
        channel.receive.return_value = request
        with (patch.dict(self.job.task["metadata"], uid="different"),
              self.assertRaisesRegex(ValueError, "Unconfirmed agent payload")):
            protocol.perform(channel)
        channel.send.assert_not_called()
        for ack in (False, 1):
            channel.reset_mock()
            channel.receive.side_effect = [deepcopy(request), {"proposal": docs.PROPOSAL, "usage": {}},
                                           {"received": ack}]
            with self.subTest(ack=ack), self.assertRaisesRegex(ValueError, "Incomplete receipt"):
                protocol.perform(channel)
            self.assertEqual([call.args[0]["op"] for call in channel.send.call_args_list], ["model", "complete"])

    def test_tool_observations_must_be_one_boolean_per_group(self):
        channel = Mock()
        services = protocol.Services(channel)
        for values in (None, [True], [1, False], ["true", True], [True, False, True]):
            channel.receive.return_value = values
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "Unverified"):
                services.check("candidate", {"source.py": "x = 2"}, "test text", ["C1", None])
        channel.send.assert_called_with({"op": "candidate", "files": protocol.digest({"source.py": "x = 2"}),
                                         "test": protocol.digest("test text"), "groups": ["C1", None]})
