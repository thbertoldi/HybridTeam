"""Local project fixture. No network, deployment, identity service or real review."""

import unittest
from copy import deepcopy
from dataclasses import replace
from unittest.mock import Mock

from hybridteam_workspace.catalog import Draft, prepare
from hybridteam_workspace.operation_grants import (
    DESTINATION,
    OPERATION,
    OperationContext,
    make_authorizer,
    permission_settings,
    tool_reference,
)

ARGS = {
    "project": "openSUSE:Factory",
    "repository": "standard",
    "architecture": "x86_64",
    "package": "bash",
    "sourceRevision": "a" * 32,
}
TOOL = {
    "name": OPERATION,
    "description": "Read a public build result",
    "inputSchema": {
        "type": "object",
        "properties": {field: {"type": "string"} for field in ARGS},
        "required": sorted(ARGS),
        "additionalProperties": False,
    },
}


def fixture(arguments, tool):
    principal = "engineer"
    namespace = "engineering"
    endpoint = "https://gateway.example/mcp"
    entries = {}

    def add(name, kind, settings, **fields):
        draft = Draft(
            name=name,
            displayName=name,
            kind=kind,
            version="1.0.0",
            settings=settings,
            **fields,
        )
        entries[name] = {
            "apiVersion": "hybridteam.local/v1alpha1",
            "kind": "CatalogEntry",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "uid": "fixture-" + name,
                "generation": 1,
                "resourceVersion": "20",
            },
            "spec": prepare(draft, entries),
            "status": {
                "decision": "Approved",
                "observedGeneration": 1,
                "approvedBy": "fixture-reviewer",
            },
        }

    add("gateway", "gateway", {"endpoint": endpoint, "transport": "Streamable HTTP"})
    add("grant", "permission", permission_settings(principal, namespace, arguments))
    add(
        "result",
        "tool",
        {
            "gateway": "gateway",
            "requiredGrant": "grant",
            "operation": OPERATION,
            "destination": DESTINATION,
        },
        reference=tool_reference(tool),
        componentVersions={"gateway": "1.0.0", "grant": "1.0.0"},
    )
    return OperationContext(principal, namespace, endpoint, True, entries)


class OperationGrantTest(unittest.TestCase):
    def setUp(self):
        self.read = Mock(return_value=fixture(ARGS, TOOL))

    def plan(self):
        return make_authorizer(
            self.read, tool_entry="result", arguments=ARGS, tool=TOOL
        )

    def test_one_fresh_read_at_planning_and_each_dispatch(self):
        authorize = self.plan()
        self.assertEqual(self.read.call_count, 1)
        self.assertIs(authorize(OPERATION, dict(reversed(ARGS.items())), TOOL), True)
        self.assertIs(authorize(OPERATION, ARGS, deepcopy(TOOL)), True)
        self.assertEqual(self.read.call_count, 3)

    def test_changes_in_identity_namespace_guard_or_bound_endpoint(self):
        authorize = self.plan()
        current = self.read.return_value
        for changes in (
            {"principal": "another"},
            {"principal": "system:serviceaccount:fixture:pilot"},
            {"principal": ""},
            {"namespace": "elsewhere"},
            {"guard_active": False},
            {"guard_active": 1},
            {"gateway_endpoint": "https://different.example/mcp"},
        ):
            with self.subTest(changes=changes):
                self.read.return_value = replace(current, **changes)
                self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
                with self.assertRaises(PermissionError):
                    self.plan()

    def test_fail_closed_when_the_source_or_an_entry_is_unavailable(self):
        authorize = self.plan()
        self.read.side_effect = RuntimeError("sensitive upstream detail")
        with self.assertRaises(PermissionError) as issue:
            self.plan()
        self.assertNotIn("sensitive", str(issue.exception))
        self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
        self.read.side_effect = None
        for missing in ("gateway", "result", "grant"):
            self.read.return_value = fixture(ARGS, TOOL)
            del self.read.return_value.entries[missing]
            self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
        self.read.return_value = None
        self.assertIs(authorize(OPERATION, ARGS, TOOL), False)

    def test_disabled_unsupported_deleted_stale_and_nonhuman_reviews(self):
        authorize = self.plan()
        for name in ("gateway", "result", "grant"):
            for field, change in (
                ("metadata", {"deletionTimestamp": "now"}),
                ("metadata", {"generation": True}),
                ("metadata", {"namespace": "wrong"}),
                ("metadata", {"name": "other"}),
                ("metadata", {"uid": ""}),
                ("metadata", {"resourceVersion": ""}),
                ("spec", {"enabled": False}),
                ("spec", {"reviewRequired": False}),
                ("spec", {"category": "Case"}),
                ("status", {"decision": "Rejected"}),
                ("status", {"approvedBy": "system:serviceaccount:fixture:pilot"}),
                ("status", {"approvedBy": " "}),
                ("status", {"observedGeneration": 2}),
                ("status", {"observedGeneration": True}),
            ):
                with self.subTest(name=name, field=field, change=change):
                    self.read.return_value = fixture(ARGS, TOOL)
                    self.read.return_value.entries[name][field].update(change)
                    self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
                    with self.assertRaises(PermissionError):
                        self.plan()

    def test_rereview_or_same_name_replacement_requires_a_new_plan(self):
        authorize = self.plan()
        for name in ("gateway", "result", "grant"):
            for field, value in (
                ("metadata", {"uid": "new"}),
                ("metadata", {"resourceVersion": "21"}),
                ("status", {"approvedBy": "other-reviewer"}),
                ("spec", {"displayName": "modified"}),
            ):
                with self.subTest(name=name, field=field, value=value):
                    self.read.return_value = fixture(ARGS, TOOL)
                    self.read.return_value.entries[name][field].update(value)
                    self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
                    self.assertIs(self.plan()(OPERATION, ARGS, TOOL), True)
            self.read.return_value = fixture(ARGS, TOOL)
            entry = self.read.return_value.entries[name]
            entry["metadata"]["generation"] = 2
            entry["status"]["observedGeneration"] = 2
            self.assertIs(authorize(OPERATION, ARGS, TOOL), False)
            self.assertIs(self.plan()(OPERATION, ARGS, TOOL), True)

    def test_exact_read_and_resource_only(self):
        authorize = self.plan()
        self.assertIs(authorize("submit_build", ARGS, TOOL), False)
        for patch in (
            {"project": "another"},
            {"package": "another"},
            {"repository": "snapshot"},
            {"architecture": "aarch64"},
            {"sourceRevision": "b" * 32},
            {"x": "extra"},
            {"sourceRevision": None},
            {"repository": "*"},
        ):
            with self.subTest(patch=patch):
                self.assertIs(authorize(OPERATION, {**ARGS, **patch}, TOOL), False)
        partial = dict(ARGS)
        del partial["sourceRevision"]
        self.assertIs(authorize(OPERATION, partial, TOOL), False)
        other = dict(ARGS, sourceRevision="b" * 32)
        self.read.return_value = fixture(other, TOOL)
        self.assertIs(authorize(OPERATION, other, TOOL), False)

    def test_descriptor_changes_require_new_review_and_replanning(self):
        authorize = self.plan()
        for key in ("description", "schema"):
            changed = deepcopy(TOOL)
            if key == "description":
                changed["description"] = "A different tool description"
            else:
                changed["inputSchema"]["properties"]["architecture"]["pattern"] = (
                    "^x86_64$"
                )
            self.assertIs(authorize(OPERATION, ARGS, changed), False)
            self.read.return_value = fixture(ARGS, changed)
            self.assertIs(authorize(OPERATION, ARGS, changed), False)
            current = make_authorizer(
                self.read, tool_entry="result", arguments=ARGS, tool=changed
            )
            self.assertIs(current(OPERATION, ARGS, changed), True)
            self.read.return_value = fixture(ARGS, TOOL)
        self.assertIs(authorize(OPERATION, ARGS, {"name": OPERATION}), False)
        self.assertIs(authorize(OPERATION, ARGS, {**TOOL, "name": "other"}), False)

    def test_invalid_or_overbroad_bindings_are_never_planned(self):
        for name, change in (
            ("gateway", {"transport": "SSE"}),
            ("gateway", {"credentialSecret": "other"}),
            ("gateway", {"purpose": "activity"}),
            ("result", {"gateway": "other"}),
            ("result", {"operation": "submit"}),
            ("result", {"destination": "https://other.example"}),
            ("grant", {"subject": "*"}),
            ("grant", {"namespace": "*"}),
            ("grant", {"resourceName": "*"}),
            ("grant", {"verb": "patch"}),
        ):
            with self.subTest(name=name, change=change):
                self.read.return_value = fixture(ARGS, TOOL)
                self.read.return_value.entries[name]["spec"]["settings"].update(change)
                with self.assertRaises(PermissionError):
                    self.plan()
        for change in (
            {"componentVersions": {"grant": "1.0.0", "gateway": "2.0.0"}},
            {"components": ["gateway"]},
            {"reference": "unreviewed"},
        ):
            self.read.return_value = fixture(ARGS, TOOL)
            self.read.return_value.entries["result"]["spec"].update(change)
            with self.assertRaises(PermissionError):
                self.plan()

    def test_endpoint_and_destination_are_separate(self):
        for endpoint in (
            "https://api.opensuse.org",
            "https://user@gateway.example/mcp",
            "https://gateway.example/mcp?token=x",
            "http://gateway.example/mcp",
        ):
            self.read.return_value = replace(
                fixture(ARGS, TOOL), gateway_endpoint=endpoint
            )
            self.read.return_value.entries["gateway"]["spec"]["settings"][
                "endpoint"
            ] = endpoint
            with self.assertRaises(PermissionError):
                self.plan()
