"""The controller can be loaded in a test Job with no Kubernetes identity."""

import os
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

FILES = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog/files"
CONTROLLER = str(FILES / "workflow.py")


class WorkflowImport(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "path", [str(FILES), *sys.path]))
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("PROJECT_NAMESPACE", None)
        self.tls = self.enterContext(patch("ssl.create_default_context"))
        self.network = self.enterContext(patch("urllib.request.urlopen", side_effect=AssertionError("No network")))

    def test_offline_import_never_opens_a_credential_or_a_connection(self):
        with patch.object(Path, "read_text", side_effect=AssertionError("No credentials")):
            module = runpy.run_path(CONTROLLER)
            with self.assertRaisesRegex(ValueError, "PROJECT_NAMESPACE"):
                module["kube"]("/api")
            with self.assertRaisesRegex(ValueError, "PROJECT_NAMESPACE"):
                module["main"]()
            with self.assertRaisesRegex(ValueError, "PROJECT_NAMESPACE"):
                runpy.run_path(CONTROLLER, run_name="__main__")
        self.tls.assert_not_called()
        self.network.assert_not_called()

    def test_entrypoint_requires_the_service_account_ca_before_starting(self):
        os.environ["PROJECT_NAMESPACE"] = "isolated-check"
        self.tls.side_effect = FileNotFoundError
        with self.assertRaises(FileNotFoundError):
            runpy.run_path(CONTROLLER, run_name="__main__")
        self.tls.assert_called_once_with(cafile="/var/run/secrets/kubernetes.io/serviceaccount/ca.crt")
        self.network.assert_not_called()

    def test_import_defers_initialization_and_reuses_the_project_context(self):
        os.environ["PROJECT_NAMESPACE"] = "isolated-check"
        module = runpy.run_path(CONTROLLER)
        self.assertTrue(module["API"].endswith("/namespaces/isolated-check"))
        self.tls.assert_not_called()
        self.assertIs(module["cluster_tls"](), self.tls.return_value)
        self.assertIs(module["cluster_tls"](), self.tls.return_value)
        self.tls.assert_called_once()
