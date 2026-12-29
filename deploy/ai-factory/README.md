# Install HybridTeam with SUSE AI Factory

HybridTeam 0.3.8 installs the task workflow and catalog on a cluster with a running Substrate 1.0.0, kagent 1.0.1 and a configured model. The 0.1.0 Blueprints below provide an earlier runtime foundation. A Rancher management cluster hosts the Factory and the extension. The selected target cluster hosts the application.

## Install the project workflow

1. On the Rancher management cluster, install SUSE AI Factory 2.4.0. Verify that the operator is available, the UI installation reports `Installed` and Rancher has cached the extension. Check the target's Fleet agent registration under **Continuous Delivery → Clusters**. [SUSE operator chart](https://github.com/SUSE/aif/blob/f018b7618828d4010e16f7a8bc8aef8b503a0e1e/charts/aif-operator/README.md)

   ```sh
   helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" upgrade --install aif-operator \
     oci://ghcr.io/suse/chart/aif-operator --version 2.4.0 -n aif-operator --create-namespace
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" -n aif-operator get deploy/aif-operator,installaiextension/aif-ui
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" -n cattle-ui-plugin-system get uiplugin/aif-ui
   ```

2. Register the chart repository, catalog and Blueprint in the Factory. Both clusters must be able to resolve the repository URL. For a local split-cluster lab, the commands below serve identical chart archives at the same in-cluster DNS name on both clusters. A shared private Helm repository can also serve the archives. Install the HybridTeam Rancher extension on the management cluster.

   ```sh
   chart_repository=$(mktemp)
   python3 tools/serve_charts.py > "$chart_repository"
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply --server-side -f "$chart_repository"
   kubectl --context "$HYBRIDTEAM_CONTEXT" apply --server-side -f "$chart_repository"
   rm -- "$chart_repository"
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/repositories/hybridteam-catalog-clusterrepo.yaml
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/blueprints/hybridteam-0.3.8.yaml
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/catalogs/hybridteam.yaml
   helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" upgrade --install hybridteam-rancher charts/hybridteam-rancher -n cattle-ui-plugin-system
   ```

3. Use a Rancher session that can install Factory workloads. In Factory 2.4.0, the native page recognizes a global administrator or a directly bound owner of the management cluster. Grant task permissions separately in the downstream Rancher project. The workflow defaults to `hybridteam-demo`. Choose an existing namespace in the intended project. For an existing catalog installation, apply the upgraded CRDs on the target before upgrading the release. [Factory access checks](https://github.com/SUSE/aif/blob/f018b7618828d4010e16f7a8bc8aef8b503a0e1e/ui/pkg/aif-ui/utils/access.ts) · [Catalog upgrade](../../docs/catalog.md)

4. In Rancher, open **SUSE AI Factory → Blueprints**, choose the **HybridTeam** catalog, select **HybridTeam v0.3.8** and click **Install**. In the wizard, enter the instance name, choose **Fleet Bundle** and the downstream cluster. In **Configuration**, review `hybridteam-catalog` and its workflow values. Review the target and submit. The catalog release installs in `hybridteam-system`.

5. Open **SUSE AI Factory → Workloads** and inspect the workload's component and target status. For an existing project workload, select **Upgrade**, choose **v0.3.8** and confirm. This revision releases worker slots on completion and respects model configuration for generation. Apply the [CatalogEntry schema](../../charts/hybridteam-catalog/crds/catalogentries.yaml) on the target for larger skills. Check [the upgrade notes](../../docs/catalog.md#scope-for-engineering-work) before running existing plans. On upgrade, apply the [EngineeringTask schema](../../charts/hybridteam-catalog/crds/engineeringtasks.yaml) on the target before upgrading the controller or either client. Older tasks remain readable. kagent creates a new immutable runtime revision and prepares its Substrate snapshot. Previously completed tasks retain their recorded revisions. On the target, enter **Cluster Explorer → HybridTeam** and choose the project namespace. [Task demonstration](../../lab/README.md#final-hack-week-demonstration)

To select a different Ollama model for task elicitation, set the project model name, manifest digest and endpoint in the workflow values. [Intake configuration and lab results](../../docs/elicitation.md)

The equivalent [AIWorkload example](aiworkloads/hybridteam-project.yaml) uses the default `local` target. Set `spec.targetClusters` to the Rancher cluster ID to install on a downstream cluster. In the lab, Fleet upgrades the `hybridteam-catalog` Helm release in place while the existing model and execution services continue serving their own releases.

## Runtime foundation prerequisites

- Substrate 1.0.0 and kagent 1.0.1 require PostgreSQL 15 or later. Apply the [kagent database setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#postgresql) and [Substrate schema](https://github.com/kagent-dev/substrate/blob/v1.0.0/pkg/postgressetup/setup.sql).
- In `kagent`, create Secrets `kagent-postgres-owner` and `kagent-postgres-readwrite`. In `ate-system`, create `substrate-postgres-owner` and `substrate-postgres-readwrite`. The respective keys are `ownerConnectionString` and `readWriteConnectionString`.
- Set up Substrate certificate pools, JWT keys and trust bundles. The manifests use the `cluster.local` trust domain. [Identity setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#set-up-certificates-and-identity)
- Provide `ate-system/rustfs-credentials` with `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` matching the Substrate chart values. Configure the project's model provider and credentials in `kagent`.

## Install the 0.1.0 runtime foundation

Run from the repository root. In a split-cluster deployment, use a trusted Helm repository reachable from both clusters and set its URL in the HybridTeam ClusterRepo. The repository generator retains the original [catalog 0.1.0 chart](releases/hybridteam-catalog-0.1.0.tgz) for this Blueprint. Its SHA-256 digest is `d9cbf236709f5aac3f9e54af9d60d015b2029cb570179b7ebea142b400853d26`.

```sh
kubectl apply -f deploy/ai-factory/prerequisites/namespaces.yaml
kubectl apply -f deploy/ai-factory/repositories/upstream-clusterrepos.yaml
python3 tools/serve_charts.py | kubectl apply --server-side -f -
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
