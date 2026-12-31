"""Download the verified project patch and test without changing the task or the checkout."""

import hashlib
import io
import json
import re
import sqlite3
import subprocess
import zipfile

from fastapi import HTTPException, Response
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.request_language import portuguese
from lab.codex_review import read_file
from lab.pilot_evidence import verified_execution
from lab.pilot_lesson import verify_candidate
from lab.project_work import delivery, require

from lab import project_work


def _readme(task, filename):
    status = task["status"]
    plan, run = status["plan"], status["run"]
    check, change = plan["check"], run["codeChange"]
    pins = {p["path"]: p["sha256"] for p in plan["sourceFiles"] + check["dependencies"]}
    changed = ", ".join(f"`{path}`" for path in change["changedFiles"])
    groups = [group for group in check["coverage"].values() if group]
    manual = ", ".join(key for key, group in check["coverage"].items() if not group)
    pt = portuguese(task["spec"]["request"])
    if pt:
        title = "Entrega do projeto"
        review = f"""Revise `change.patch` e `{filename}` antes de usar o código.
Confira as alterações em {changed} e compare as asserções com os critérios da tarefa.
O download não registra aceite, não aplica a mudança e não comprova implantação."""
        manual_label = "Critérios sem teste automático"
        setup = """## Conferir a mudança

Extraia o ZIP fora do repositório. Use uma cópia confiável e limpa do projeto no commit
base indicado acima. Na raiz dessa cópia, ajuste o caminho da pasta extraída.
Confira se o primeiro comando Git mostra o commit base e o segundo não lista alterações."""
        retest = """## Repetir as verificações

Use Linux com Python 3.12 ou superior, `/usr/bin/python3`, Bubblewrap (`bwrap`)
e namespaces de usuário habilitados. Confira os arquivos antes de executar o exemplo.
O código abaixo reconstrói a proposta em memória. O runner local isola os grupos e a
suíte completa com Bubblewrap, sem rede. Ele carrega o teste como `check.py` e prepara
os módulos e dependências nos caminhos de importação esperados. Não rode o teste direto no host."""
        limits = """Compare as linhas com os resultados por critério no Studio. A versão original
deve falhar em pelo menos um grupo. A proposta deve passar em todos os grupos e na suíte.
Erro de importação ou isolamento impede a confirmação. A repetição local não reproduz
o ambiente Kubernetes inteiro. Revise separadamente os critérios e efeitos fora dos testes."""
        original, candidate, suite = "Original", "Proposta", "Suíte completa"
    else:
        title = "Project delivery"
        review = f"""Review `change.patch` and `{filename}` before using the code.
Inspect the changes to {changed} and compare the assertions with the task criteria.
Downloading this archive does not record acceptance, apply the change or establish deployment."""
        manual_label = "Criteria without automated checks"
        setup = """## Check the change

Extract the ZIP outside the repository. Use a clean, trusted checkout of the project
at the base commit above. From its root, set the path to the extracted directory.
Confirm the first Git command shows the base commit and the second lists no changes."""
        retest = """## Repeat the checks

Use Linux with Python 3.12 or newer, `/usr/bin/python3`, Bubblewrap (`bwrap`)
and user namespaces enabled. Inspect the files before running this example.
The code below reconstructs the proposal in memory. The local runner isolates each group
and the full suite with Bubblewrap and no network. It loads the test as `check.py` and sets
up the modules and dependencies at the expected import paths. Never run the test directly on the host."""
        limits = """Compare the output with each criterion in Studio. The original should fail
at least one group. The proposal should pass all groups and the full suite.
Import or isolation errors prevent confirmation. This local run cannot reproduce the entire
Kubernetes environment. Review criteria and effects outside the tests separately."""
        original, candidate, suite = "Original", "Proposal", "Full suite"
    if manual:
        review += f"\n\n{manual_label} · {manual}."
    return f"""# {title}

- Base · `{plan["baseCommit"]}`
- {"Execução" if pt else "Execution"} · `{status["executionId"]}`
- SHA-256 `change.patch` · `{change["patchSha256"]}`
- SHA-256 `{filename}` · `{check["sha256"]}`

{review}

{setup}

```sh
bundle=/path/to/extracted-directory
git rev-parse HEAD
git status --short
git apply --check "$bundle/change.patch"
```

{retest}

```sh
python3 -I -B -S - "$bundle" <<'PY'
import re
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "tools"))
from codex_check import check_files
from codex_delivery import replay

def read(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(path)
    return data.decode("utf-8")

bundle = Path(sys.argv[1])
test = read(bundle / "{filename}", "{check["sha256"]}")
patch = read(bundle / "change.patch", "{change["patchSha256"]}")
pins = {json.dumps(pins, indent=4)}
before = {{name: read(Path(name), digest) for name, digest in pins.items()}}
after = before.copy()
blocks = re.split(r"(?=^--- a/[^\\n]+\\n\\+\\+\\+ b/[^\\n]+\\n@@ )", patch, flags=re.MULTILINE)[1:]
for name, block in zip({change["changedFiles"]!r}, blocks, strict=True):
    after[name] = replay(name, before[name], block)

groups = {groups!r}
baseline = [check_files(before, test, group) for group in groups]
proposed = [check_files(after, test, group) for group in groups]
for group, first, second in zip(groups, baseline, proposed):
    print(group, "{original}", first, "{candidate}", second)
suite = check_files(after, test)
print("{suite}", suite)
if all(baseline) or not all(proposed) or not suite:
    raise SystemExit(1)
PY
```

{limits}
"""


def verified_delivery(project, db, user, name):
    """Bind the task, reviewed test and patch to the same verified delivery."""
    task, item = project_work.verification_for(project, db, user, name)
    require(phase(task) == "Succeeded" and task["metadata"]["name"] == name
            and re.fullmatch("studio-[a-f0-9-]{36}", name), "A successful project delivery is required.")
    # History may include expired evidence. Recheck current attachments and the technical receipt separately.
    execution, receipt = verified_execution(task, db, project.store.artifacts)
    verify_candidate(execution, require_memory=False)
    status = task["status"]
    plan, run = status["plan"], status["run"]
    check = plan["check"]
    test = item["test"].encode("utf-8")
    require(plan.get("deliveryProtocol") == delivery.PROTOCOL
            and check["module"] == "test_project_" + item["digest"][:16]
            and item["files"] == [entry["path"] for entry in plan["sourceFiles"]]
            and item["dependencies"] == [entry["path"] for entry in check["dependencies"]]
            and item["brief"] == task["spec"]["brief"]
            and item.get("referenceDigest") == task["spec"].get("referenceDigest")
            and check["coverage"] == delivery.coverage(task, item["brief"]["acceptance"], item["test"])
            and hashlib.sha256(test).hexdigest() == check["sha256"], "The reviewed project test changed.")
    folder = project.batch / name
    require(not folder.is_symlink(), "Invalid delivery folder.")
    patch = read_file(folder / "change.patch")
    require(hashlib.sha256(patch).hexdigest() == run["codeChange"]["patchSha256"]
            and run["result"].endswith("```diff\n" + patch.decode("utf-8") + "```"), "The saved patch changed.")
    return task, item, patch, receipt


def _contents(project, db, user, name):
    task, item, patch, _ = verified_delivery(project, db, user, name)
    status = task["status"]
    filename = status["plan"]["check"]["module"] + ".py"
    return status["executionId"], {"change.patch": patch, filename: item["test"].encode("utf-8"),
                                   "README.md": _readme(task, filename)}


def bundle(project, user, name) -> Response:
    """Return only the verified bytes from one read transaction."""
    require(project.scope.get("kind") == "project", "Project deliveries are disabled.", 403)
    try:
        with project.store.db() as db:
            db.execute("BEGIN")
            execution, contents = _contents(project, db, user, name)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError,
            OSError, sqlite3.Error, subprocess.SubprocessError):
        raise HTTPException(409, "The saved project delivery cannot be verified.") from None
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for path, data in contents.items():
            archive.writestr(zipfile.ZipInfo(path), data, compress_type=zipfile.ZIP_DEFLATED)
    return Response(output.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}-delivery.zip"',
        "X-Execution-Id": execution,
        "Cache-Control": "no-store",
    })
