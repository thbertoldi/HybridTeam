# Install HybridTeam with SUSE AI Factory

The two Blueprints target SUSE AI Factory 2.4.0. Install the dependencies first so that their CRDs exist before the application creates custom resources. The sample AIWorkloads target the `local` cluster. Set `spec.targetClusters` for a downstream installation.

## Prerequisites

- Substrate 1.0.0 and kagent 1.0.1 require PostgreSQL 15 or later. Apply the [kagent database setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#postgresql) and [Substrate schema](https://github.com/kagent-dev/substrate/blob/v1.0.0/pkg/postgressetup/setup.sql).
- In `kagent`, create Secrets `kagent-postgres-owner` and `kagent-postgres-readwrite`. In `ate-system`, create `substrate-postgres-owner` and `substrate-postgres-readwrite`. The respective keys are `ownerConnectionString` and `readWriteConnectionString`.
- Set up Substrate certificate pools, JWT keys and trust bundles. The manifests use the `cluster.local` trust domain. [Identity setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#set-up-certificates-and-identity)
- Provide `ate-system/rustfs-credentials` with `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` matching the Substrate chart values. Configure the project's model provider and credentials in `kagent`.

## Register the charts and install

Run from the repository root. In a split-cluster deployment, use a trusted Helm repository reachable from both clusters and set its URL in the HybridTeam ClusterRepo.

```sh
kubectl apply -f deploy/ai-factory/prerequisites/namespaces.yaml
kubectl apply -f deploy/ai-factory/repositories/upstream-clusterrepos.yaml
python3 tools/serve_charts.py | kubectl apply -f -
kubectl apply -f deploy/ai-factory/repositories/hybridteam-catalog-clusterrepo.yaml
kubectl apply -f deploy/ai-factory/blueprints/
kubectl apply -f deploy/ai-factory/catalogs/hybridteam.yaml
kubectl apply -f deploy/ai-factory/aiworkloads/hybridteam-dependencies.yaml
kubectl get aiworkload hybridteam-dependencies -n default -w
```

When the dependencies are ready, install the application.

```sh
kubectl apply -f deploy/ai-factory/aiworkloads/hybridteam.yaml
kubectl get aiworkload hybridteam -n default -w
```

Install the Rancher extension on the management cluster with extension support enabled.

```sh
helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" install hybridteam-rancher charts/hybridteam-rancher -n cattle-ui-plugin-system
```

## Controller image

For the x86_64 [OBS build](../../packaging/obs/kagent-controller/README.md), use this override under the AIWorkload's `spec`.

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

## Validate

`python3 deploy/ai-factory/tests/validate.py` checks the schemas, chart versions, renders and chart repository. Supply `--kube-context CONTEXT` for server-side dry-run. Use `AIF_CRD_DIR` for local schemas or `HELM` to select the Helm executable.
