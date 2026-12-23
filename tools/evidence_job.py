"""Collect a pair of Studio captures inside a dedicated local Kubernetes Job."""

import json
import re

import ephemeral_smoke as smoke
from ephemeral_kube import NODE, TRIAL_NAME, TrialError

SCENARIOS = {
    "source-changed": "Issue changed during editing",
    "source-paused": "Source paused during editing",
}
IMAGE_PATTERN = r"localhost/hybridteam-evidence@sha256:[0-9a-f]{64}"
HASH = r"[0-9a-f]{64}"
MAX_LOG = 3 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise TrialError(message)


def read_record(log):
    # Ignore fixture lifecycle lines. A partial or repeated capture is not a report.
    require(len(log) < MAX_LOG, "Capture exceeds the log budget.")
    frames = [line for line in log.splitlines() if line.startswith("HT1")]
    require(
        len(frames) >= 2
        and frames[-1] == "HT1-END"
        and all(frame.startswith("HT1 ") for frame in frames[:-1]),
        "Incomplete capture.",
    )
    return json.loads("".join(line[4:] for line in frames[:-1]))


class Capture:
    DEADLINE = 90

    def __init__(self, api, image, build, target, criterion, scenario):
        require(
            re.fullmatch(IMAGE_PATTERN, image)
            and re.fullmatch(HASH, build)
            and re.fullmatch(HASH, target)
            and re.fullmatch(r"C[1-9][0-9]{0,3}", criterion)
            and scenario in SCENARIOS,
            "Invalid capture request.",
        )
        self.api, self.IMAGE, self.build = api, image, build
        self.target, self.criterion, self.scenario = target, criterion, scenario
        self.result = None

    def job(self, namespace, labels, annotations):
        require(re.fullmatch(TRIAL_NAME, namespace), "Invalid environment.")
        self.namespace = namespace
        self.trial = namespace.removeprefix("ht-trial-")
        manifest = smoke.job(namespace, labels, annotations)
        spec = manifest["spec"]
        pod = spec["template"]["spec"]
        spec["activeDeadlineSeconds"] = pod["activeDeadlineSeconds"] = self.DEADLINE
        pod["volumes"] = [{"name": "scratch", "emptyDir": {"sizeLimit": "256Mi"}}]
        self.command = [
            "/bin/node",
            "/workspace/lab/runner-job.cjs",
            self.build,
            self.trial,
            self.target,
            self.criterion,
            self.scenario,
        ]
        self.limits = {"cpu": "2", "memory": "1Gi", "ephemeral-storage": "384Mi"}
        pod["containers"][0].update(
            image=self.IMAGE,
            command=self.command,
            volumeMounts=[{"name": "scratch", "mountPath": "/tmp"}],
            resources={
                "requests": {"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "64Mi"},
                "limits": self.limits,
            },
        )
        return manifest

    def image_matches(self, observed):
        # containerd can report the multi-platform index instead of the pinned platform
        # manifest. Require both digests on the exact same node image, never just a tag.
        if observed in {self.IMAGE, self.IMAGE.split("@")[1]}:
            return True
        if not re.fullmatch(r"[^\s@]+@sha256:[a-f0-9]{64}", observed):
            return False
        images = self.api.request("/api/v1/nodes/" + NODE)["status"]["images"]
        return any({self.IMAGE, observed} <= set(item["names"]) for item in images)

    def outcome(self, job, pods):
        status = job.get("status", {})
        conditions = {c["type"] for c in status.get("conditions", []) if c["status"] == "True"}
        require(not conditions & {"Failed", "FailureTarget"}, "Studio capture Job failed.")
        if "Complete" not in conditions:
            return None
        require(status.get("succeeded") == len(pods) == 1, "Expected one successful capture Pod.")
        pod = pods[0]
        meta, spec = pod["metadata"], pod["spec"]
        (container,) = spec["containers"]
        (state,) = pod["status"]["containerStatuses"]
        image_id = state["imageID"]
        security = spec["securityContext"]
        process = container["securityContext"]
        require(
            spec["nodeName"] == NODE
            and spec["automountServiceAccountToken"] is False
            and not spec.get("initContainers")
            and not spec.get("ephemeralContainers")
            and len(spec["volumes"]) == 1
            and "emptyDir" in spec["volumes"][0]
            and security["runAsUser"] == security["runAsGroup"] == 65532
            and security["seccompProfile"]["type"] == "RuntimeDefault"
            and process["allowPrivilegeEscalation"] is False
            and process["readOnlyRootFilesystem"] is True
            and process["capabilities"]["drop"] == ["ALL"]
            and not process.get("privileged")
            and container["image"] == self.IMAGE
            and container["imagePullPolicy"] == "Never"
            and container["command"] == self.command
            and not container.get("args")
            and not container.get("env")
            and not container.get("envFrom")
            and container["resources"]["limits"] == self.limits
            and state["name"] == smoke.NAME
            and self.image_matches(image_id)
            and state["state"]["terminated"]["exitCode"] == 0,
            "Unexpected capture Pod or image.",
        )
        name = meta["name"]
        require(re.fullmatch(r"runtime-check-[a-z0-9]+", name), "Unexpected capture Pod name.")
        path = f"/api/v1/namespaces/{self.namespace}/pods/{name}"
        data = read_record(
            self.api._command("get", f"--raw={path}/log?container={smoke.NAME}&limitBytes={MAX_LOG}")
        )
        require(self.api.request(path)["metadata"]["uid"] == meta["uid"], "Capture Pod changed.")
        for key, expected in {
            "target": self.target,
            "scope": "feature",
            "environment": self.trial,
            "build": self.build,
            "criterion": self.criterion,
            "scenario": self.scenario,
        }.items():
            require(data.get(key) == expected, "Unexpected capture binding.")
        self.result = data
        return {
            "podUID": meta["uid"],
            "imageID": image_id,
            "exitCode": 0,
            "startedAt": status["startTime"],
            "completedAt": status["completionTime"],
        }
