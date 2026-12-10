"""Inspect the session's project rights and manage person-specific Kubernetes role bindings."""

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

RBAC = "rbac.authorization.k8s.io"
ROLES = {
    "reader": (
        "Project reader",
        "Read project tasks and catalog entries.",
        "Role",
        "hybridteam-project-reader",
    ),
    "author": ("Task author", "Submit tasks and evaluate your deliveries.", "Role", "hybridteam-task-author"),
    "curator": (
        "Catalog curator",
        "Create, revise and remove project catalog entries.",
        "ClusterRole",
        "{release}-curator",
    ),
    "reviewer": (
        "Catalog reviewer",
        "Approve or reject a revision of a component or Case.",
        "ClusterRole",
        "{release}-reviewer",
    ),
    "connections": (
        "Activity source manager",
        "Read tasks and configure activity connections.",
        "Role",
        "hybridteam-project-connections",
    ),
}


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str = Field(min_length=1, max_length=253)
    assigned: bool
    uid: str = Field(min_length=1, max_length=64)
    revision: str = Field(min_length=1, max_length=100)

    @field_validator("username")
    @classmethod
    def human(cls, value):
        if value.startswith("system:") or not value.isprintable():
            raise ValueError("Enter the project user's Kubernetes identity.")
        return value


def register_access(app, rancher, session, release):
    signed_in_user = Depends(session)
    base = rancher.apis + "/" + RBAC + "/v1/namespaces/" + rancher.namespace + "/rolebindings/"

    def binding(token, key):
        name = "hybridteam-members-" + key
        item = rancher.call("GET", base + name, token)
        role = ROLES[key]
        expected = {"apiGroup": RBAC, "kind": role[2], "name": role[3].format(release=release)}
        meta = item.get("metadata", {})
        if (
            meta.get("name") != name
            or meta.get("namespace") != rancher.namespace
            or meta.get("deletionTimestamp")
            or not meta.get("uid")
            or not meta.get("resourceVersion")
            or item.get("roleRef") != expected
        ):
            raise HTTPException(409, "The cluster binding does not match this project role.")
        members = item.get("subjects") or []
        if any(
            m.get("kind") != "User"
            or m.get("apiGroup") != RBAC
            or not m.get("name")
            or m["name"].startswith("system:")
            for m in members
        ):
            raise HTTPException(
                409, "The cluster binding contains an identity outside individual user assignments."
            )
        return meta, members

    @app.get("/api/access")
    def overview(user=signed_in_user):
        token = user["token"]
        tasks = rancher.permitted(token, "list", "engineeringtasks")
        catalog = rancher.permitted(token, "list", "catalogentries")
        if not (tasks or catalog):
            raise HTTPException(403, "Project access required.")
        effective = {
            "Read tasks": tasks,
            "Read catalog": catalog,
            "Submit tasks": rancher.permitted(token, "create", "engineeringtasks"),
            "Register catalog entries": rancher.permitted(token, "create", "catalogentries"),
            "Review catalog revisions": rancher.permitted(
                token, "patch", "catalogentries", subresource="status"
            ),
            "Configure activity connections": rancher.manages_sources(token),
        }
        roles = []
        for key, (title, description, _, _) in ROLES.items():
            name = "hybridteam-members-" + key
            row = {"key": key, "title": title, "description": description, "canEdit": False}
            if rancher.permitted(token, "get", "rolebindings", name, RBAC):
                try:
                    meta, members = binding(token, key)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    row["unavailable"] = True
                else:
                    row.update(
                        uid=meta["uid"],
                        revision=meta["resourceVersion"],
                        users=sorted(m["name"] for m in members),
                        canEdit=rancher.permitted(token, "patch", "rolebindings", name, RBAC),
                    )
            roles.append(row)
        return {
            "identity": user["owner"],
            "namespace": rancher.namespace,
            "effective": effective,
            "roles": roles,
        }

    @app.post("/api/access/{key}")
    def assign(key: str, change: Assignment, user=signed_in_user):
        if key not in ROLES:
            raise HTTPException(404, "Unknown project role.")
        token = user["token"]
        name = "hybridteam-members-" + key
        if not rancher.permitted(token, "patch", "rolebindings", name, RBAC):
            raise HTTPException(403, "Permission to manage this role in the project is required.")
        meta, members = binding(token, key)
        if (change.uid, change.revision) != (meta["uid"], meta["resourceVersion"]):
            raise HTTPException(409, "The membership changed. Review the current assignments.")
        current = any(s["name"] == change.username for s in members)
        if current != change.assigned:
            if change.assigned:
                members = [*members, {"apiGroup": RBAC, "kind": "User", "name": change.username}]
            else:
                members = [m for m in members if m["name"] != change.username]
            rancher.call(
                "PATCH",
                base + name,
                token,
                {
                    "metadata": {"uid": change.uid, "resourceVersion": change.revision},
                    "subjects": members,
                },
                patch=True,
            )
        return {"role": key, "username": change.username, "assigned": change.assigned}
