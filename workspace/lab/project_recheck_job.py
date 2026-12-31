"""Recheck one authorized project revision in one isolated delivery Job."""

from dataclasses import dataclass
from uuid import UUID

import delivery_payload
from hybridteam_workspace.evidence import fingerprint
from lab.followup_cluster import ClusterError, require

from lab import followup_jobs as jobs


@dataclass(frozen=True, repr=False)
class _Prepared:
    destination: str
    parts: tuple[tuple[str, str], ...]
    command: tuple[str, ...]
    groups: tuple[str | None, ...]


def _destination(cluster):
    return fingerprint([cluster.public(), cluster.allowed_dependencies])


def prepare(cluster, files, test, groups):
    """Seal the approved modules and ordered criteria, ending with the full suite."""
    require(isinstance(groups, list) and len(groups) > 1 and groups[-1] is None
            and all(isinstance(g, str) for g in groups[:-1]) and len(set(groups)) == len(groups), "coverage")
    parts, command = delivery_payload.prepare(files, test, groups)
    return _Prepared(_destination(cluster), tuple(parts.items()), tuple(command), tuple(groups))


def run(cluster, request_id, prepared, verify, checkpoint):
    """Release ordered results only after validation and confirmed cleanup of this Job."""
    require(isinstance(prepared, _Prepared) and prepared.destination == _destination(cluster), "destination")
    require(callable(verify) and callable(checkpoint), "authorization")
    require(isinstance(request_id, str), "request")
    try:
        request = UUID(request_id)
    except ValueError as exc:
        raise ClusterError("request") from exc
    require(request.version == 4 and request_id in (str(request), request.hex), "request")
    name = "cth-check-" + request.hex + "-a"
    groups = list(prepared.groups)
    verify()
    with cluster.connect() as api, jobs.workload(
        api, name, "main", dict(prepared.parts), list(prepared.command), verify, checkpoint
    ) as (manifest, uid, deadline, record):
        jobs.finished(api, manifest, uid, deadline)
        raw, receipt = jobs.collect(api, manifest, uid, "main", delivery_payload.output_limit(groups))
        record.update(receipt)
        verify()
        values = delivery_payload.parse(raw, groups)
    require(record.get("cleaned") is True, "cleanup")
    return values
