# HybridTeam in the SUSE AI Factory catalog

This directory packages **HybridTeam**, the project's software factory, as two
SUSE AI Factory `v1alpha1` Blueprints plus the install inputs they need:

| Blueprint | Purpose |
| --- | --- |
| `hybridteam-dependencies` 0.1.0 | Substrate and kagent CRDs plus the node-local Substrate atelet. |
| `hybridteam` 0.1.0 | Substrate control plane, kagent v1.0.1 and `hybridteam-catalog` 0.1.0. |

The `hybridteam` Blueprint is the application. The dependencies Blueprint is
separate because the staged AI Factory `v1alpha1` Blueprint schema has no
component ordering or `dependsOn` field: all components in one Blueprint are
rendered together. Unifying them is unsafe while the substrate chart renders
custom resources whose CRDs come from `substrate-crds`, and kagent needs the
Substrate control plane. The one-time dependency bootstrap is:
apply the dependencies Blueprint, wait for its CRDs and atelet, then apply
HybridTeam. This is a workload deployed by AI Factory, not an AI Factory
installation.

`catalogs/hybridteam.yaml` is a membership record owned by this deploy tree. It
lists only the two Blueprint families defined here; it does not import or
publish an external catalog. The Blueprints carry the matching
`ai-factory.suse.com/catalog: hybridteam` provenance label.

Current status: the foundation is validated offline (schema, chart pins, chart
renders, local chart repository, API dry-run). No cluster install has been
claimed or performed from this tree.

## Chart pins

| Component | Chart | Version | Repository |
| --- | --- | --- | --- |
| Substrate CRDs | `substrate-crds` | 1.0.0 | `oci://ghcr.io/kagent-dev/substrate/helm` |
| Substrate atelet | `substrate-atelet` | 1.0.0 | `oci://ghcr.io/kagent-dev/substrate/helm` |
| Substrate control plane | `substrate` | 1.0.0 | `oci://ghcr.io/kagent-dev/substrate/helm` |
| kagent CRDs | `kagent-crds` | 1.0.1 | `oci://ghcr.io/kagent-dev/kagent/helm` |
| kagent | `kagent` | 1.0.1 | `oci://ghcr.io/kagent-dev/kagent/helm` |
| HybridTeam catalog | `hybridteam-catalog` | 0.1.0 | configurable ClusterRepo |

The kagent chart already bundles its `kagent-tools` and `oauth2-proxy`
dependencies in the packaged chart. No extra ClusterRepo is needed for them.
Substrate and kagent do **not** deploy PostgreSQL, and kagent creates its
worker pool and Harnesses only because the Blueprint sets those values.

Verified OCI manifest digests:

| Chart | Digest |
| --- | --- |
| `kagent` 1.0.1 | `sha256:1c491dde742b91acd8056786177279d3ba8d61fc2c314f6dce66d00ea4bfe9c1` |
| `kagent-crds` 1.0.1 | `sha256:6fda1c3d10ebc67b7e38dc8361700aeb5ee73fcc205c5fd2cc2de9e1b85eeb` |
| `substrate` 1.0.0 | `sha256:2098ad8f79e8d00ffe5647286745ed1bf65531ce0b930175d83c8645345ac546` |
| `substrate-crds` 1.0.0 | `sha256:2d1b331c4774dcb88d2d5ebcb017b294a43b4bfb5abeca719534bbc73c14c8d4` |
| `substrate-atelet` 1.0.0 | `sha256:d1f92b24afe45c34b87f56446fb450f46c3e13869951df475867c7096ddf403f` |

## Repository registration

Apply the two public OCI repositories:

```sh
kubectl apply -f deploy/ai-factory/repositories/upstream-clusterrepos.yaml
```

The single-cluster pilot uses an in-cluster chart repository generated from the
real packaged charts. It serves `hybridteam-catalog-0.1.0.tgz` and
`hybridteam-rancher-0.1.0.tgz` from a pinned nginx Deployment behind the
Service used by the ClusterRepo:

```sh
python3 tools/serve_charts.py | kubectl apply -f -
kubectl apply -f deploy/ai-factory/repositories/hybridteam-catalog-clusterrepo.yaml
```

The ClusterRepo URL is
`http://hybridteam-charts.hybridteam-charts.svc`. The generator packages both
product charts, builds `index.yaml`, stores the files in a ConfigMap, and runs
`ghcr.io/nginx/nginx-unprivileged` at the digest pinned by
`charts/hybridteam-rancher/values.yaml`. The pilot verification fetched the
actual chart from that in-cluster URL.

For split clusters, replace the ClusterRepo URL with a private HTTPS chart
repository reachable from the target cluster; the repository must serve the same
`index.yaml` and chart packages. A private Git origin for the chart sources will
be selected later. The validation script also performs a local HTTP package,
index, pull and render round trip.

## Prerequisites

```sh
kubectl apply -f deploy/ai-factory/prerequisites/namespaces.yaml
```

The `kagent` namespace carries `ate.dev/api-access=true`, which Substrate
v1.0.0 requires before the controller starts.

Substrate also needs its certificate and JWT pools before its pods can start.
Use the `kubectl-ate` plugin from the Substrate v1.0.0 release:

```sh
kubectl create namespace podcertificate-controller-system --dry-run=client -o yaml | kubectl apply -f -
for pool in service-dns-ca-pool postgres-ca-pool pod-identity-ca-pool; do
  kubectl ate admin make-ca-pool --ca-id=1 --key-type=ED25519 \
    --name="$pool" --secret-namespace=podcertificate-controller-system
done
kubectl ate admin make-jwt-pool --key-id=1 \
  --name=actor-id-jwt-pool --secret-namespace=ate-system
kubectl ate admin make-ca-pool --ca-id=1 --key-type=ED25519 \
  --name=actor-id-ca-pool --secret-namespace=ate-system
kubectl ate admin make-ca-pool --ca-id=1 --key-type=ECDSAP256 \
  --name=egress-mitm-ca-pool --secret-namespace=ate-system
```

Follow the upstream [identity setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#set-up-certificates-and-identity)
for the remaining API authentication and trust-bundle steps. Both Blueprints
assume the `cluster.local` trust domain. If the cluster uses another DNS domain,
change the SPIFFE IDs in both `substrate` components and set
`global.clusterDomain` for kagent through AIWorkload `componentValues`.

PostgreSQL 15 or later is an external prerequisite. Create one database and run
the upstream setup scripts for both components, then create the connection
Secrets in each release namespace:

| Namespace | Secret | Key |
| --- | --- | --- |
| `kagent` | `kagent-postgres-owner` | `ownerConnectionString` |
| `kagent` | `kagent-postgres-readwrite` | `readWriteConnectionString` |
| `ate-system` | `substrate-postgres-owner` | `ownerConnectionString` |
| `ate-system` | `substrate-postgres-readwrite` | `readWriteConnectionString` |

Use the upstream procedures rather than inventing a database chart:
[kagent database setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#postgresql)
and [Substrate database setup](https://github.com/kagent-dev/substrate/blob/v1.0.0/pkg/postgressetup/setup.sql).
The development PostgreSQL from `kagent install` is not part of this Blueprint.

Create the RustFS credentials Secret used by the separate atelet release:

```sh
kubectl create secret generic rustfs-credentials -n ate-system \
  --from-literal=AWS_ACCESS_KEY_ID="$RUSTFS_ACCESS_KEY" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$RUSTFS_SECRET_KEY"
```

Use the same values as the Substrate chart's `rustfs.accessKey` and
`rustfs.secretKey`. The Blueprint keeps the chart defaults, so set both sides if
you change them.

The kagent chart still creates its default OpenAI `ModelConfig`, which references
the `kagent-openai` Secret. Create that Secret, set a different provider through
AIWorkload `componentValues`, or replace the binding in the catalog chart. The
Blueprint does not put a model key in Git. The Blueprint does not enable
gRPC reflection; enable it only if a client actually needs server reflection.

## Install

Install the dependency Blueprint first and wait for its CRDs and atelet:

```sh
kubectl apply -f deploy/ai-factory/blueprints/hybridteam-dependencies-0.1.0.yaml
kubectl apply -f deploy/ai-factory/catalogs/hybridteam.yaml
kubectl apply -f deploy/ai-factory/aiworkloads/hybridteam-dependencies.yaml
kubectl get aiworkload hybridteam-dependencies -n default -w
kubectl get crd | grep -E 'ai-factory|kagent|ate.dev'
```

Then install the application:

```sh
kubectl apply -f deploy/ai-factory/blueprints/hybridteam-0.1.0.yaml
kubectl apply -f deploy/ai-factory/aiworkloads/hybridteam.yaml
kubectl get aiworkload hybridteam -n default -w
```

The examples target `local`. Replace `targetClusters` for downstream clusters.
The dependencies Blueprint must finish before the application starts because the
Substrate control plane chart creates CRs whose definitions come from the CRD
charts, and kagent needs the Substrate WorkerPool and atelet identity path. The
remaining components in the application Blueprint start together; the
controllers reconcile until the Substrate API and kagent are both ready.

## Readiness

**Foundation ready** means the Blueprint objects pass the real schema, all pinned
charts render with the embedded values, and the HybridTeam chart is served from
the registered repository. That is what `tests/validate.py` establishes without
installing anything.

**Full software-factory ready** additionally requires a real PostgreSQL database
with both setup scripts, both sets of connection Secrets, the RustFS credential,
a working model binding, the real `hybridteam-catalog` chart, and a successful
run of the HybridTeam catalog workload. Do not report the foundation as a full
installation.

## OBS controller image

The Blueprint defaults to `ghcr.io/kagent-dev/kagent/controller:1.0.1`.
On an x86_64 target, the following AIWorkload `spec.componentValues` override
selects the public OBS build of that controller by digest. The UI, tools
and worker images retain their chart defaults. [OBS package and build logs](https://build.opensuse.org/package/show/home:thbertoldi:HybridTeam/kagent-controller)

```yaml
componentValues:
  - componentName: kagent
    values:
      controller:
        image:
          registry: registry.opensuse.org
          repository: home/thbertoldi/hybridteam/containers/hybridteam/kagent-controller
          tag: "1.0.1@sha256:a773869b938a81b4420e8dcb1ab4605e36161396dd86a71d399958be65aa0bd8"
```

## Optional Rancher management UI

The default HybridTeam Blueprint targets the workload cluster and does not install
the Rancher dashboard extension. `charts/hybridteam-rancher` 0.1.0 is the
optional product chart for the Rancher management cluster. `tools/serve_charts.py`
packages it alongside the catalog chart so the same in-cluster repository can
serve it, but the Blueprint does not reference it and does not install or upgrade
Rancher.

Install it separately on the Rancher management cluster after selecting the
target cluster where `hybridteam-catalog` is installed. Use a namespace that
Rancher loads UI plugins from and the management cluster's own repository
registration; do not add it to the workload AIWorkload.

## Validation

```sh
python3 deploy/ai-factory/tests/validate.py
```

The script checks the AI Factory 2.4.0 schemas, catalog membership, chart
versions, rendered Blueprint values, strict lint for both HybridTeam charts
and an HTTP chart repository round trip. It downloads the schemas from the
pinned SUSE/aif commit and verifies their SHA-256 digests. Set `AIF_CRD_DIR`
to use a local copy and `HELM` to select the Helm binary.

To check admission on a disposable cluster, run

```sh
python3 deploy/ai-factory/tests/validate.py --kube-context <disposable-context>
```

It never installs or changes cluster state; the optional step is
`kubectl apply --dry-run=server` only.
