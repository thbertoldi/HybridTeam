"""Exercise the private port-forward lifecycle using a stand-in child with no network access."""

import base64
import hashlib
import json
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding
from lab.followup_cluster import Cluster, ClusterError

from lab import agent_tunnel

POD = "cth-task-0123456789-abcde"
READY = "print('Forwarding from 127.0.0.1:42829 -> 9471')\n"


def authority():
    key = Ed25519PrivateKey.generate()
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "synthetic.invalid")])
    now = datetime.now(UTC)
    return (x509.CertificateBuilder().subject_name(name).issuer_name(name).serial_number(1)
            .public_key(key.public_key()).not_valid_before(now).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, None).public_bytes(Encoding.PEM))


class AgentTunnel(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ca = authority()
        (folder / "ca").write_bytes(self.ca)
        (folder / "token").write_text("synthetic-credential")
        self.cluster = Cluster("lab", "task-project", "https://api.invalid:6443", folder / "ca", folder / "token",
                               "unused", hashlib.sha256(self.ca).hexdigest(), "", 60)
        self.which = self.enterContext(patch.object(agent_tunnel.shutil, "which", return_value="/usr/bin/kubectl"))
        self.script = READY + "time.sleep(30)"
        spawn = subprocess.Popen

        def fake(command, **options):
            self.home = Path(options["cwd"])
            self.child = spawn([sys.executable, "-I", "-B", "-S", "-u", "-c", "import sys, time\n" + self.script],
                               **options)
            return self.child

        self.launch = self.enterContext(patch.object(subprocess, "Popen", side_effect=fake))

    def test_preflight_requires_kubectl_and_both_namespace_channel_grants(self):
        api = Mock(cluster=self.cluster)
        self.which.return_value = None
        with self.assertRaisesRegex(ClusterError, "tunnel"):
            agent_tunnel.preflight(api)
        api.request.assert_not_called()
        self.which.return_value = "/bin/kubectl"
        allowed = {"status": {"allowed": True}}
        for rejection in ({}, {"allowed": False}, {"allowed": True, "denied": True}):
            api.request.side_effect = [allowed, {"status": rejection}]
            with self.assertRaisesRegex(ClusterError, "permission"):
                agent_tunnel.preflight(api)
        api.request.reset_mock()
        api.request.side_effect = [allowed, allowed]
        agent_tunnel.preflight(api)
        self.assertEqual([req.args[2]["spec"]["resourceAttributes"] for req in api.request.call_args_list],
                         [{"namespace": self.cluster.namespace, "group": "", "resource": "pods",
                           "subresource": "portforward", "verb": verb} for verb in ("get", "create")])
        self.launch.assert_not_called()

    def assert_cleaned(self):
        self.assertIsNotNone(self.child.returncode)
        self.assertTrue(self.child.stdout.closed)
        self.assertFalse(self.home.exists())

    def test_explicit_destination_and_disposable_private_home(self):
        with agent_tunnel.tunnel(self.cluster, POD) as port:
            self.assertEqual(port, 42829)
            self.assertIsNone(self.child.poll())
            self.which.assert_called_once_with("kubectl", path="/usr/local/bin:/usr/bin:/bin")
            args, options = self.launch.call_args
            config = self.home / "kubeconfig"
            self.assertEqual(args[0], [
                "/usr/bin/kubectl", "--kubeconfig", str(config), "--cache-dir", str(self.home / "cache"),
                "--namespace", "task-project", "port-forward", "--address", "127.0.0.1", f"pod/{POD}", ":9471",
            ])
            self.assertEqual(options["env"], {"HOME": str(self.home), "TMPDIR": str(self.home), "PATH": "",
                                              "KUBECTL_KUBERC": "false", "KUBERC": "off"})
            self.assertEqual(options["stdin"], subprocess.DEVNULL)
            self.assertEqual(options["stderr"], subprocess.DEVNULL)
            self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            self.cluster.ca.write_bytes(b"replaced")
            data = json.loads(config.read_text())
            self.assertEqual(data["clusters"], [{"name": "task", "cluster": {
                "server": self.cluster.server, "certificate-authority-data": base64.b64encode(self.ca).decode("ascii"),
            }}])
            self.assertEqual(data["users"], [{"name": "dispatcher", "user": {"tokenFile": str(self.cluster.token)}}])
            self.assertEqual(data["contexts"], [{"name": data["current-context"], "context": {
                "cluster": "task", "namespace": self.cluster.namespace, "user": "dispatcher",
            }}])
            self.assertNotIn("synthetic-credential", str((data, args, options)))
        self.assert_cleaned()
        self.assertEqual(self.cluster.token.read_text(), "synthetic-credential")

    def test_invalid_destination_and_changed_or_malformed_ca_never_spawn(self):
        for pod in ("", "--help", "pod/other", "a b", "other:8080", "../test", "a\n", "a" * 64):
            with (self.subTest(pod=pod), self.assertRaisesRegex(ClusterError, "^tunnel$"),
                  agent_tunnel.tunnel(self.cluster, pod)):
                self.fail()
        self.cluster.ca.write_bytes(b"no certificate")
        for cluster in (self.cluster, replace(self.cluster, ca_digest=hashlib.sha256(b"no certificate").hexdigest())):
            with self.assertRaisesRegex(ClusterError, "^tunnel$"), agent_tunnel.tunnel(cluster, POD):
                self.fail()
        self.launch.assert_not_called()

    def test_no_fallback_and_no_process_diagnostics_in_errors(self):
        self.which.return_value = None
        with self.assertRaisesRegex(ClusterError, "^tunnel$"), agent_tunnel.tunnel(self.cluster, POD):
            self.fail()
        self.launch.assert_not_called()
        self.which.return_value = "/usr/bin/kubectl"
        self.launch.side_effect = PermissionError("private-path")
        with self.assertRaisesRegex(ClusterError, "^tunnel$") as error, agent_tunnel.tunnel(self.cluster, POD):
            self.fail()
        self.assertTrue(error.exception.__suppress_context__)
        self.assertFalse(Path(self.launch.call_args.kwargs["cwd"]).exists())

    def test_only_exact_loopback_forwarding_is_ready(self):
        for line in ("", "private response", "Forwarding from 0.0.0.0:42000 -> 9471",
                     "Forwarding from 127.0.0.1:42000 -> 9472", "Forwarding from 127.0.0.1:0 -> 9471",
                     "Forwarding from 127.0.0.1:65536 -> 9471", "x" * 100):
            self.script = f"print('private diagnostic', file=sys.stderr)\nprint({line!r})\ntime.sleep(30)"
            with (self.subTest(line=line), self.assertRaisesRegex(ClusterError, "^tunnel$"),
                  agent_tunnel.tunnel(self.cluster, POD)):
                self.fail()
            self.assert_cleaned()

    def test_early_exit_and_partial_line_timeout(self):
        for script in ("sys.exit(3)", "print('Forwarding from ', end='')\ntime.sleep(30)"):
            self.script = script
            with (patch.object(agent_tunnel, "READY_TIMEOUT", 0.3), self.assertRaisesRegex(ClusterError, "^tunnel$"),
                  agent_tunnel.tunnel(self.cluster, POD)):
                self.fail()
            self.assert_cleaned()

    def test_drain_output_and_force_shutdown_without_masking_exchange_failure(self):
        self.script = ("import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n" + READY
                       + "sys.stdout.write('x' * 2_000_000)\nopen('drained', 'w').close()\ntime.sleep(30)")
        with (patch.object(agent_tunnel, "STOP_TIMEOUT", 0.2), self.assertRaisesRegex(ClusterError, "^identity$"),
              agent_tunnel.tunnel(self.cluster, POD)):
            deadline = time.monotonic() + 3
            while not (self.home / "drained").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue((self.home / "drained").exists())
            raise ClusterError("identity")
        self.assert_cleaned()
        self.assertEqual(self.child.returncode, -signal.SIGKILL)
