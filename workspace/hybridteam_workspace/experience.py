"""Find project precedents without changing a brief, selecting a component or granting access."""

from urllib.parse import quote

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .component_review import CASE_GUARD, intake_guard_current, reviewed_case
from .evidence import binding, fingerprint
from .rancher import task_summary
from .retrieval import cutoff, search


class Inquiry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


def case_policy(rancher, token):
    base = rancher.apis + "/admissionregistration.k8s.io/v1/"
    try:
        policy, binding_record = (
            rancher.call("GET", base + kind + "/" + CASE_GUARD, token)
            for kind in ("validatingadmissionpolicies", "validatingadmissionpolicybindings")
        )
        if intake_guard_current(policy, binding_record):
            return
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
    raise HTTPException(409, "The project Case review policy is unavailable. No Cases were searched.")


def case_record(entry, namespace):
    meta = entry["metadata"]
    source = reviewed_case(meta["name"], entry, namespace)
    if not source:
        return None
    settings = entry["spec"].get("settings") or {}
    label = entry["spec"].get("displayName") or source["name"]
    applies = settings.get("applicability") or settings.get("intakeReason")
    if not applies or not applies.strip():
        return None
    exceptions = [settings.get(k) for k in ("counterexample", "scopeExcludedTerms", "intakeExcludedTerms",
                                              "intakeOutcomeExclusions")]
    limits = " · ".join(dict.fromkeys(v for v in exceptions if v))
    if len(limits) > 4096:
        return None
    return {
        **source, "kind": "case", "digest": fingerprint([source, meta["resourceVersion"], entry["spec"]]),
        "title": label, "applies": applies, "exception": limits,
    }


def delivery_record(task, namespace):
    # Local, explicit history search is separate from the publication list used for planning.
    meta = task["metadata"]
    if meta.get("namespace") != namespace or meta.get("deletionTimestamp"):
        return None
    receipt = binding(task)
    if not receipt:
        return None
    summary = task_summary(task)
    outcome = (task["spec"].get("brief") or {}).get("outcome", "")
    if not outcome.strip():
        return None
    return {
        "kind": "delivery", "name": summary["name"], "title": summary["request"][:512],
        "applies": outcome, "exception": "", "verdict": summary["accepted"], "phase": summary["phase"],
        "digest": fingerprint([receipt, meta["resourceVersion"], summary["accepted"]]),
    }


def register_experience(app, rancher, reader, pilot):
    signed_in_reader = Depends(reader)

    @app.post("/api/experience/search")
    def find(body: Inquiry, user=signed_in_reader):
        token, namespace = user["token"], rancher.namespace
        local = pilot is not None
        resource = "engineeringtasks" if local else "catalogentries"
        project = pilot.scope["project"] if local else namespace
        project_record = delivery_record if local else case_record

        def authorize():
            rancher.require(token, "list", resource)
            rancher.require(token, "get", resource)
            if local:
                pilot.check_scope()
                if rancher.who(token) != user["owner"]:
                    raise HTTPException(403, "The project identity changed.")
            else:
                case_policy(rancher, token)

        authorize()
        snapshot = {}
        for entry in rancher.items(token, resource):
            record = project_record(entry, namespace)
            if record:
                snapshot[record["digest"]] = record
        documents = [{k: r[k] for k in ("digest", "title", "applies", "exception")} for r in snapshot.values()]
        result = search(body.text, documents, limit=5, project=project, explore=True)
        authorize()
        matches = []
        for match in result.pop("matches"):
            previous = snapshot.get(match["digest"])
            if not previous:
                continue
            try:
                current = rancher.call("GET", rancher.project + "/" + resource + "/" +
                                       quote(previous["name"], safe=""), token)
            except HTTPException as exc:
                if exc.status_code in (404, 409):
                    continue
                raise
            if project_record(current, namespace) == previous:
                tentative = match["method"] == "semantic" and match["semanticScore"] < cutoff(result["model"])
                matches.append({**previous, **match, "tentative": tentative})
        return {"retrieval": result, "matches": matches}
