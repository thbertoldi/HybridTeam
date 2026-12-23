# Evidence Runner for Studio

A developer asks for a guide to handling a stale issue. The engineering agent writes the guide. A reviewer still needs to see what someone editing a real draft would experience. The Evidence Runner exercises the named Studio build with a synthetic issue and attaches observations to the corresponding criteria. Compare the wording in **Delivery** against the screenshots and HTTP observations in **Supporting evidence**.

## Who does what

```mermaid
sequenceDiagram
  participant O as Task owner and lab operator
  participant T as EngineeringTask
  participant A as kagent on Substrate
  participant R as Evidence Runner
  participant J as Temporary Kubernetes Job
  participant S as Studio
  O->>R: Authorize task UID, plan, checks, Studio commit, build and image
  R->>R: Rebuild the committed Studio snapshot offline
  O->>T: Run the confirmed plan
  T->>A: Dispatch through the workflow controller
  A-->>T: Delivery and execution receipt
  R->>T: Read current task and check receipt against plan
  loop Each authorized criterion
    R->>J: Start a fixed exercise with a fresh namespace
    J-->>R: Packaged revision, build, entrypoint hash and capture
    R->>R: Compare with the rebuild and verify the Pod image
    R->>J: Verify ownership, remove namespace and confirm absence
  end
  R->>S: Stage validated results in the local evidence store
  R->>T: Publish references in one conditional metadata update
  S-->>O: Compare the delivery and observations
```

A skill can suggest a check. The operator chooses which checks are allowed. The agent cannot start a Job, select a URL, replace the image, submit a command or authorize its own work. The runner treats the reply as data. A task using the existing test design or documentation skills can use the runner without the [optional planning skill](evidence-lab.md).

This implementation is a single-use operator process in the dedicated workstation lab. It watches a specific planned, running or completed task. A failed agent turn or an input request stops collection. Only an unevaluated, successfully completed, tool-free engineering run whose plan and runtime agree can be collected. The human decides whether to accept the work. Studio keeps the assessment bound to its evidence revision.

## Exercise and limits

| Scenario | Action after editing ENG-7 | Expected observations |
| --- | --- | --- |
| `source-changed` | Change the body without changing the issue ID or timestamp and sync again | Submission returns 409, edits survive, no new task |
| `source-paused` | Pause the connection in another tab | Submission returns 409, edits survive, no new task |

Each Job runs the built UI, Studio API, disposable SQLite database, local tracker fixture and Chromium. It compares two states of **one build**. A completed Job can report a regression. Red discrepancies remain visible. A harness failure, missing image, changed review or unconfirmed cleanup prevents publication of the batch.

The [temporary environment lifecycle](temporary-environments.md) provides a fresh restricted namespace, verified ownership and conditional deletion. The browser Job uses a pinned, cached image, no service account token, an unprivileged UID, a read-only root and a 256 MiB scratch volume. It requests 250m CPU, 256 MiB memory and 64 MiB local ephemeral storage. Limits are two CPUs, 1 GiB memory and 384 MiB local ephemeral storage. The Job and Pod deadlines are 90 seconds. The namespace lease is five minutes. Each scenario gets its own environment. The [reusable browser](evidence-lab.md) remains a separate local option.

The Job receives an opaque target digest, build, criterion, scenario and trial ID. It reads the Studio commit from a file packaged in the image. It receives no task text or workspace credentials. The operator reads the bounded report from the owned Pod log, checks the Pod UID again, and checks the capture digests before publishing. Logs contain the synthetic screenshots. Use this only with the bundled synthetic tracker. The images are visible to authorized project readers in Studio.

## Reproduce locally

Use the dedicated Linux x86_64 lab. The operator needs the existing project workspace, its private environment, the dedicated kind kubeconfig and permission to read the task, patch its metadata and run [temporary Jobs](temporary-environments.md). The current Kubernetes identity must match the task owner. The browser never receives Kubernetes credentials. The prototype uses the lab operator's existing privileges.

### Prepare the local image

Use the locked Studio CPython 3.12 environment, the browser dependencies from the [review walkthrough](delivery-evidence.md#run-an-isolated-example) and the workstation's Chromium headless shell. The [staging script](../workspace/lab/stage-runner.py) expects the openSUSE lab's library and font layout, a relocatable Python installation and the repository's installed dependencies. It copies those trusted local binaries to build a private test image. Keep the image local.

Review the local HEAD commit first. The [builder](../tools/evidence_build.py) exports the UI sources, API, both linked Python modules, fixtures and Job entrypoint from that commit. It builds the UI offline in a temporary directory. Uncommitted edits, `HT_STUDIO_DIST` and `HT_STATIC` have no effect on the selected Studio inputs. The staging script prints the build SHA-256 and packages the full commit, build and entrypoint SHA-256 in `/workspace/lab/runner-source.json`.

```sh
revision=$(git rev-parse --verify 'HEAD^{commit}')
stage="$(mktemp -d)/build"
build=$(workspace/.venv/bin/python -B workspace/lab/stage-runner.py --revision "$revision" "$stage")
cat "$stage/rootfs/workspace/lab/runner-source.json"
tag="localhost/hybridteam-evidence:$revision-$build"
docker build --network=none -t "$tag" "$stage"
```

Import the image into the dedicated local node. This example uses the local containerd socket inside the kind node. Wait for the image digest to appear in the node inventory before running a check. A different cached image at the same tag cannot substitute for the selected digest.

```sh
node=hw26-agents-control-plane
docker image save "$tag" | docker exec -i "$node" ctr -n k8s.io images import --snapshotter overlayfs -
digest=$(docker exec "$node" ctr -n k8s.io images ls | awk -v tag="$tag" '$1==tag {print $3}')
image="localhost/hybridteam-evidence@$digest"
docker exec "$node" ctr -n k8s.io images tag "$tag" "$image"
```

### Arm one delivery

In a private shell, load the existing Studio service environment. Use the task's current UID and confirmed plan fingerprint. Review the scenarios against the actual acceptance text before authorizing them. For example, for changed and paused issue criteria in that order, run the following from the repository root.

```sh
set -a
source "$HOME/.local/share/hackweek-26-agents/workspace-demo/workspace.env"
set +a
workspace/.venv/bin/python -B tools/evidence_runner.py \
  --task "$task" --uid "$uid" --plan "$plan" \
  --revision "$revision" --build "$build" --image "$image" \
  --check C1=source-changed --check C2=source-paused
```

Without `--run` this prints the requested scope offline. Preview also accepts older commands without a revision. Append `--run` to arm the watcher. This requires the full `--revision`. Before contacting the cluster, the operator checks that the selected commit is still HEAD and rebuilds it with the same local dependencies. A different build stops the run.

Start the planned task through the normal workflow. The runner waits up to ten minutes for the agent. It never starts a second model turn. It also supports a completed task. The Job rehashes the compiled UI, API, fixtures and entrypoint in the image. A missing or mismatched source receipt stops publication. The runner skips a recorded check only when the Studio commit, build and pinned image all match. Older captures remain readable. Rebuild older images from a commit that includes the source-reporting Job entrypoint.

Inspect **Lab environment and inputs** for the Studio commit, build, image, Job, Pod, tracker revisions and cleanup. The stored runner receipt includes `revision`, `build`, `entrypointSHA256`, the pinned `image` and observed `imageID`. The tracker revisions describe the synthetic issue. The **Sources** view includes the full recorded references.

## What still needs work

- The operator selects a trusted Studio commit, toolchain and image. The local rebuild and Job checks rely on that trust. They provide no independent attestation of the image or its dependencies. The tested commit alone cannot establish which revision the task intended, who authored it or whether the agent contributed to it.
- This pilot exercises a known product build. It never applies a generated patch, clones a user branch or executes untrusted project code. Browser and fixture restrictions do not provide cluster network isolation.
- A single operator and one Studio database are assumed. Process loss can leave a namespace or an unpublished row. Use the [recovery procedure](temporary-environments.md#review-interrupted-cleanup) on partial cleanup. Do not rely on a permanent cleanup controller.
- The next step for shared installations is a project-scoped runner identity, delegated permission checked at dispatch, independently attested builds and durable artifact retention. Add links from authenticated connector receipts when a real PR or deployment is created. A manually supplied PR link remains an owner reference.

See the [operator](../tools/evidence_runner.py), [Job contract](../tools/evidence_job.py), [browser entry point](../workspace/lab/runner-job.cjs), [build tests](../workspace/tests/test_evidence_build.py) and [runner tests](../workspace/tests/test_evidence_runner.py).
