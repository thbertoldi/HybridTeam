"""The Studio templates must fit both draft formats with their entire text."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from hybridteam_workspace.catalog import Draft, prepare, summarize
from lab.pilot_memory import Document, validate_document

TEMPLATES = Path(__file__).resolve().parents[1] / "ui/src/skills"
CAPABILITIES = {
    "suse-dashboard-design": "observability.dashboard.design",
    "otel-collector-review": "otel.pipeline.review",
    "obs-build-plan": "obs.build.prepare",
    "ibs-build-plan": "ibs.build.prepare",
}


class SkillTemplates(unittest.TestCase):
    def test_templates_meet_both_schemas_and_grant_nothing(self):
        for name, capability in CAPABILITIES.items():
            with self.subTest(skill=name):
                text = (TEMPLATES / name / "SKILL.md").read_text(encoding="utf-8")
                header, main = text.split("\n---\n\n# ")
                info = {
                    k: json.loads(v)
                    for line in header.splitlines()
                    if ": " in line
                    for k, v in [line.strip().split(": ", 1)]
                }
                self.assertEqual(info["name"], name)
                title, body = main.split("\n\n", 1)
                body, limits = body.split("\n\n## Limits\n\n")
                limits, origin = limits.split("\n\n## Source\n\n")
                doc = Document(
                    kind="Skill",
                    name=name,
                    capability=capability,
                    title=title,
                    applies=info["description"],
                    version=info["version"],
                    body=body,
                    exception=limits,
                    source=origin.strip(),
                )
                validate_document(doc.model_dump(), SimpleNamespace(entries={}))
                draft = Draft(
                    kind="skill",
                    name=doc.name,
                    displayName=doc.title,
                    enabled=False,
                    description=doc.applies,
                    version=doc.version,
                    capabilities=[capability],
                    settings={"instructions": text},
                )
                spec = prepare(draft, {})
                self.assertEqual(spec["settings"], {"instructions": text})
                self.assertEqual(spec["capabilities"], [capability])
                self.assertEqual(spec["componentVersions"], {})
                self.assertFalse(spec["enabled"])
                self.assertTrue(spec["reviewRequired"])
                entry = {
                    "metadata": {
                        "name": name,
                        "namespace": "project",
                        "uid": "fixture",
                        "generation": 1,
                        "resourceVersion": "1",
                    },
                    "spec": spec,
                }
                self.assertEqual(
                    summarize(entry, guard=True)["reviewState"], "Pending review"
                )
