"""Local execution scope and optional, anonymous activity imports for Studio."""

import json
import os
from urllib.parse import quote

from fastapi import HTTPException
from hybridteam_workspace.sources import (
    GITHUB_API,
    ProviderHTTPError,
    Sources,
    public_activity,
)
from hybridteam_workspace.store import digest

REPO = "thbertoldi/HybridTeam"
SITE = {
    "id": "github",
    "kind": "github",
    "name": "GitHub",
    "base": GITHUB_API,
    "projects": {REPO: {}},
}
SCOPE = {"site": "github", "project": REPO, "ref": "main"}
PUBLIC = {
    "public-github": {"kind": "github", "name": "GitHub", "base": GITHUB_API},
    "public-gitlab": {
        "kind": "gitlab",
        "name": "GitLab",
        "base": "https://gitlab.com/api/v4",
    },
}


class PilotSources(Sources):
    """Only the launcher's original GitHub scope can hold a task source pin."""

    def __init__(self, project, transport=None):
        sites = [SITE] if project.has_code else []
        if os.environ.get("HT_PUBLIC_FORGES") == "1":
            sites.extend({"id": key, **site} for key, site in PUBLIC.items())
        super().__init__(sites, transport)
        self.project = project
        self.pin = {
            "name": "github-hybridteam",
            "version": "1.0.0",
            "generation": 1,
            "uid": digest(json.dumps(SCOPE, sort_keys=True, separators=(",", ":"))),
        }

    def is_public_forge(self, site_id):
        return site_id in PUBLIC and site_id in self.sites

    def options(self):
        sites = super().options()
        for site in sites:
            if self.is_public_forge(site["id"]):
                site["publicReadOnly"] = True
        return sites

    def catalog_options(self, rancher, token):
        rancher.who(token)
        if not self.project.has_code:
            return []
        return [
            {
                **SCOPE,
                "displayName": "HybridTeam on GitHub · local scope",
                "catalogRevision": self.pin,
            }
        ]

    def require_revision(self, rancher, token, revision, scope):
        rancher.who(token)
        if (
            not self.project.has_code
            or revision != self.pin
            or any(scope.get(k) != v for k, v in SCOPE.items())
        ):
            raise HTTPException(
                403, "This connection is outside the local GitHub scope."
            )
        self.project.check_scope()

    def verify_public(self, site_id, project, ref):
        """Resolve the canonical path and branch without accepting a host or a credential."""
        if not self.is_public_forge(site_id):
            raise HTTPException(403, "Public repository imports are disabled.")
        self.validate(site_id, project, ref)
        site = PUBLIC[site_id]
        github = site["kind"] == "github"
        path = (
            "/repos/" + quote(project, safe="/")
            if github
            else "/projects/" + quote(project, safe="")
        )
        try:
            with self._reader(site, site["base"]) as get:
                data = get(path)
                name = data.get("full_name" if github else "path_with_namespace")
                if (
                    not isinstance(name, str)
                    or name.lower() != project.lower()
                    or data.get("visibility") != "public"
                    or github
                    and data.get("private") is not False
                ):
                    raise HTTPException(
                        422, "Choose a public repository on this provider."
                    )
                branch = ref or data.get("default_branch")
                if not isinstance(branch, str) or not 0 < len(branch) <= 150:
                    raise HTTPException(
                        422, "Choose a repository with a readable branch."
                    )
                self.validate(site_id, name, branch)
                if (
                    github
                    and self.project.has_code
                    and name.lower() == REPO.lower()
                    and branch == SCOPE["ref"]
                ):
                    raise HTTPException(
                        409,
                        "Use the local GitHub source for this repository and branch.",
                    )
                if ref:
                    endpoint = "/branches/" if github else "/repository/branches/"
                    if get(path + endpoint + quote(ref, safe="")).get("name") != ref:
                        raise HTTPException(422, "Check the repository and branch.")
                return name, branch
        except ProviderHTTPError as exc:
            if exc.provider_status == 404:
                raise HTTPException(
                    422, "Check the public repository path and branch."
                ) from exc
            raise HTTPException(
                502, "Could not read this public repository. Try again later."
            ) from exc
        except (AttributeError, TypeError, ValueError) as exc:
            raise HTTPException(
                502, "The provider returned invalid repository details."
            ) from exc

    def read(self, cfg):
        site = cfg["site"]
        if not self.is_public_forge(site):
            if not cfg.get("catalogRevision"):
                raise HTTPException(403, "This source needs the local GitHub pin.")
            return super().read(cfg)
        self.verify_public(site, cfg["project"], cfg["ref"])
        return public_activity(PUBLIC[site]["kind"], cfg["project"], super().read(cfg))

    def recheck_github(self, cfg, event):
        if not self.project.has_code or any(cfg.get(k) != v for k, v in SCOPE.items()):
            raise HTTPException(
                403, "This connection is outside the local GitHub scope."
            )
        super().recheck_github(cfg, event)
