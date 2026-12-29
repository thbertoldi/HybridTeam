"""Run the private comparison. Only the temporary socket created by the accompanying launcher is used."""

import argparse
import hashlib
import json
import os
import platform
import random
import tempfile
import time
from contextlib import closing
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet
from fastapi import HTTPException
from hybridteam_workspace.store import Store
from lab.pilot_project import PilotProject, worker

from lab import pilot_memory as memory

from .encoder import REVISION, Encoder
from .scoring import ARMS, HERE, calibrate, challenge, fixtures, metrics
from .search import PROJECT, Trial, project_index, seed, setup, timing

SCOPE = HERE.parents[2] / "docs/examples/studio-codex.json"


def summary(rows):
    return {
        arm: metrics((set(row["expected"]), row[arm]) for row in rows) for arm in ARMS
    }


def tune(trial, questions):
    # Tune on separate topics. The test and regression labels are never passed to a retriever.
    for mode in ("text", "vector"):

        def rows(question, arm=mode):
            return [
                (trial.docs[d].key, s) for d, s in trial.candidates(arm, question.text)
            ]

        trial.gates[mode] = calibrate(
            (q.expected, rows(q)) for q in questions if q.split == "calibration"
        )


def evaluate(trial, questions, repeats):
    tune(trial, questions)
    results = [
        dict(
            split=q.split,
            group=q.group,
            request=q.text,
            expected=sorted(q.expected),
            **{arm: trial.retrieve(arm, q.text) for arm in ARMS},
        )
        for q in questions
    ]
    evaluation = [r for r in results if r["split"] == "evaluation"]
    by_group = {
        name: summary([r for r in evaluation if r["group"] == name])
        for name in sorted({r["group"] for r in evaluation})
    }
    return {
        "gates": trial.gates,
        "results": results,
        "evaluation": summary(evaluation),
        "groups": by_group,
        "regression": summary([r for r in results if r["split"] == "regression"]),
        "latency": latencies(trial, evaluation, repeats),
    }


def latencies(trial, rows, repeats):
    samples = {arm: [] for arm in ARMS}
    cpu = dict.fromkeys(ARMS, 0.0)
    encoding = dict.fromkeys(ARMS, 0.0)
    rng = random.Random(24)
    for _ in range(repeats):
        calls = [(r, arm) for r in rows for arm in ARMS]
        rng.shuffle(calls)
        for row, mode in calls:
            previous_ms = trial.encode_ms
            cpu_start = time.process_time()
            start = time.perf_counter()
            actual = trial.retrieve(mode, row["request"])
            samples[mode].append((time.perf_counter() - start) * 1000)
            cpu[mode] += (time.process_time() - cpu_start) * 1000
            encoding[mode] += trial.encode_ms - previous_ms
            if actual != row[mode]:
                raise RuntimeError("An identical lookup produced a different ranking")
    return {
        mode: {
            **timing(values),
            "meanClientCpuMs": cpu[mode] / len(values),
            "meanEncodingMs": encoding[mode] / len(values),
            "meanOtherMs": (sum(values) - encoding[mode]) / len(values),
        }
        for mode, values in samples.items()
    }


def prepare(trial, text, choice):
    project = trial.project
    spec = {
        "request": text,
        "brief": project.brief(text),
        "requirements": project.requirements,
        "planRevision": 1,
    }
    if choice:
        spec["referenceDigest"] = choice
    task = {"metadata": {"uid": "offline-comparison"}, "spec": spec, "status": {}}
    job = project.compose(task, {"revision": "0" * 64}, trial.db)
    plan = task["status"]["plan"]
    if worker.sha(job.prompt) != plan["promptSha256"]:
        raise RuntimeError("Prepared prompt does not match plan")
    return plan, len(job.prompt.encode())


def plan_trial(trial, results):
    # Only the three in-scope token reporting requests use the operator's pinned file and regression test.
    output = []
    key = next(r.digest for r in trial.docs.values() if r.key == "usage")
    for row in results:
        if row["split"] != "regression" or row["expected"] != ["usage"]:
            continue
        query = row["request"]

        bare, size = prepare(trial, query, None)
        picked, with_ref = prepare(trial, query, key)
        changed = sorted(
            k for k in bare.keys() | picked.keys() if bare.get(k) != picked.get(k)
        )
        if changed != ["fingerprint", "memoryReference", "promptSha256"]:
            raise RuntimeError("A reference changed the fixed execution scope")
        output.append(
            {
                "request": query,
                "offeredBy": [a for a in ARMS if "usage" in row[a]],
                "firstFor": [a for a in ARMS if row[a][:1] == ["usage"]],
                "without": bare["promptSha256"],
                "with": picked["promptSha256"],
                "changedFields": changed,
                "extraBytes": with_ref - size,
                "agent": bare["agent"],
                "components": [c["name"] for c in bare["components"]],
            }
        )
    return output


def seed_controls(pg, key):
    # Simulate stale index rows and a different tenant with identical text and embeddings.
    for tag, project, approved, current in (
        ("other", "elsewhere", True, True),
        ("pending", PROJECT, False, True),
        ("superseded", PROJECT, True, False),
    ):
        pg.execute(
            """INSERT INTO ht_search SELECT %s,%s,%s,%s,search,embedding
                      FROM ht_search WHERE digest=%s""",
            (project, tag, approved, current, key),
        )


def governance(trial):
    db, pg = trial.db, trial.pg
    key = next(r.digest for r in trial.docs.values() if r.key == "usage")
    query = "Report token usage by verdict."
    seed_controls(pg, key)
    before = {arm: trial.retrieve(arm, query) for arm in ARMS}
    if any("usage" not in names for names in before.values()):
        raise RuntimeError("Withdrawal control requires an initial match in every arm")
    db.execute(
        "INSERT INTO pilot_reviews VALUES(?,?,?,?)",
        (key, "withdraw", memory.ACCOUNT, memory.timestamp()),
    )
    after = {arm: trial.retrieve(arm, query) for arm in ARMS}
    if any("usage" in names for names in after.values()):
        raise RuntimeError("A revoked reference was returned")
    try:
        prepare(trial, query, key)
    except HTTPException as error:
        if error.status_code != 409 or "memory revision" not in error.detail:
            raise
    else:
        raise RuntimeError("A revoked reference could still be pinned")
    return {
        "before": before,
        "after": after,
        "withdrawnPin": 409,
        "projectionFilters": ["other project", "not approved", "superseded"],
    }


def scale(trial, n):
    queries = [
        "Report token usage by verdict.",
        "Keep focus in a modal dialog.",
        "Rehearse PostgreSQL backup restore.",
        "Buscar as páginas da coleção seguindo o cursor.",
    ]

    def probes():
        return [
            {"request": q, **{arm: trial.retrieve(arm, q) for arm in ARMS}}
            for q in queries
        ]

    extra = [
        {
            "name": f"policy-{i}",
            "kind": "Knowledge",
            "title": f"Released interface policy {i}",
            "applies": "Versioned public REST service contracts and version support windows.",
            "exception": "Internal endpoints.",
            "body": "Confirm the supported release interval.",
        }
        for i in range(n - len(trial.docs))
    ]
    if not extra:
        raise ValueError("Scale must exceed the base corpus")
    baseline = probes()
    baseline_latency = latencies(trial, baseline, 5)
    more = seed(trial.db, trial.project, extra)
    trial.docs.update({r.digest: r for r in more})
    build = project_index(trial.pg, more, trial.model)
    rows = probes()
    return {
        "size": n,
        "extraBuild": build,
        "baselineQueries": baseline,
        "baselineLatency": baseline_latency,
        "latency": latencies(trial, rows, 5),
        "queries": rows,
    }


def run(
    socket,
    model_dir,
    scale_count,
    *,
    delivery=False,
    execute=None,
    out=None,
    concurrent=0,
):
    if concurrent and (delivery or scale_count or not 2 <= concurrent <= 8):
        raise ValueError(
            "Run --concurrent with 2 to 8 clients separately from --delivery or --scale"
        )
    if bool(execute is not None) != bool(out is not None) or (
        (execute is not None and not delivery) or (delivery and scale_count)
    ):
        raise ValueError(
            "Use --delivery alone to plan or add both --execute DIGEST and --out NEW_DIR"
        )
    corpus, questions = fixtures()
    files = ["library.tsv", "queries.tsv"]
    if concurrent:
        additions, rows = challenge(corpus, questions)
        files.extend(("additions.tsv", "challenge.tsv"))
    model = Encoder(model_dir)
    data = {
        "corpusSize": len(corpus),
        "python": platform.python_version(),
        "model": REVISION,
        "coldMs": model.startup_ms,
        "hashes": {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in files
        },
    }
    with (
        tempfile.TemporaryDirectory() as tmp,
        psycopg.connect(
            host=str(socket),
            dbname="postgres",
            user="postgres",
            port=5432,
            connect_timeout=5,
        ) as pg,
        closing(
            PilotProject(Path(tmp), "fixture", SCOPE, memory=True, enabled=False)
        ) as project,
    ):
        if pg.execute("SHOW listen_addresses").fetchone()[0]:
            raise RuntimeError("This lab requires an isolated Unix socket")
        if concurrent and pg.execute("SHOW data_directory").fetchone()[0] != (
            "/var/lib/postgresql/data/disposable"
        ):
            raise RuntimeError(
                "Shared projections require the disposable database from run.sh"
            )
        setup(pg, shared=bool(concurrent))
        data["versions"] = pg.execute(
            "SELECT current_setting('server_version'),extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone()
        store = Store(Path(tmp), Fernet.generate_key(), "synthetic")
        project.bind(store)
        with store.db(write=True) as db:
            records = seed(db, project, corpus)
        data["index"] = project_index(pg, records, model)
        if concurrent:
            from .load import compare

            with store.db() as db:
                trial = Trial(project, db, pg, model, records)
                tune(trial, questions)
                with store.db(write=True) as writer:
                    extra = seed(writer, project, additions)
                trial.docs.update({r.digest: r for r in extra})
                data["extraBuild"] = project_index(pg, extra, model)
                data.update(corpusSize=len(trial.docs), gates=trial.gates)
                key = next(r.digest for r in records if r.key == "usage")
                seed_controls(pg, key)
                pg.commit()
                data.update(compare(trial, rows, concurrent, socket, key))
                return data
        with store.db() as db:
            db.execute("BEGIN")
            trial = Trial(project, db, pg, model, records)
            if delivery:
                from .delivery import compare

                return compare(trial, data, execute, out)
            data.update(evaluate(trial, questions, 3))
            data["plans"] = plan_trial(trial, data["results"])
            if scale_count:
                data["scale"] = scale(trial, scale_count)
            data["controls"] = governance(trial)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("--scale", type=int, default=0)
    parser.add_argument(
        "--concurrent",
        type=int,
        choices=range(2, 9),
        default=0,
        help="Run the bilingual challenge with one and then N clients in a disposable database",
    )
    parser.add_argument(
        "--delivery", action="store_true", help="Plan the nine single-file comparisons"
    )
    parser.add_argument(
        "--execute",
        help="Dispatch this exact delivery digest to Codex (uses the operator allowance)",
    )
    parser.add_argument(
        "--out", type=Path, help="New absolute private output directory for --execute"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            run(
                Path(os.environ["HT_TRIAL_SOCKET"]),
                args.model_dir,
                args.scale,
                delivery=args.delivery,
                execute=args.execute,
                out=args.out,
                concurrent=args.concurrent,
            ),
            indent=2,
            ensure_ascii=False,
        )
    )
