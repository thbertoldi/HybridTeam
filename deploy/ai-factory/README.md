# Install Clear to Humans with SUSE AI Factory

The HybridTeam 0.3.9 Blueprint installs the task workflow and catalog on a cluster with a running Substrate 1.0.0, kagent 1.0.1 and a configured model. A Rancher management cluster hosts the Factory and the extension. The selected target cluster hosts the application.

The current catalog (0.3.9), Rancher extension (0.2.4) and optional [Liz bridge](../../charts/hybridteam-liz/README.md) (0.1.1) charts update their default container images. The Blueprint installs only the catalog. Upgrade the extension and any Liz installation separately. Review existing `workflow.image` overrides for the catalog and `image` overrides for Rancher and Liz. An override can keep a previous image in use.

## Install the project workflow

1. On the Rancher management cluster, install SUSE AI Factory 2.4.0. Verify that the operator is available, the UI installation reports `Installed` and Rancher has cached the extension. Check the target's Fleet agent registration under **Continuous Delivery → Clusters**. [SUSE operator chart](https://github.com/SUSE/aif/blob/f018b7618828d4010e16f7a8bc8aef8b503a0e1e/charts/aif-operator/README.md)

   ```sh
   helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" upgrade --install aif-operator \
     oci://ghcr.io/suse/chart/aif-operator --version 2.4.0 -n aif-operator --create-namespace
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" -n aif-operator get deploy/aif-operator,installaiextension/aif-ui
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" -n cattle-ui-plugin-system get uiplugin/aif-ui
   ```

2. Register the chart repository, catalog and Blueprint in the Factory. Both clusters must be able to resolve the repository URL. For a local split-cluster lab, the commands below serve identical chart archives at the same in-cluster DNS name on both clusters. A shared private Helm repository can also serve the archives. The generator serves only the current catalog and extension by default. [Check existing workloads](#migrate-an-existing-project) before replacing a repository in use.

   ```sh
   chart_repository=$(mktemp)
   python3 tools/serve_charts.py > "$chart_repository"
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply --server-side -f "$chart_repository"
   kubectl --context "$HYBRIDTEAM_CONTEXT" apply --server-side -f "$chart_repository"
   rm -- "$chart_repository"
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/repositories/hybridteam-catalog-clusterrepo.yaml
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/blueprints/hybridteam-0.3.9.yaml
   kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/ai-factory/catalogs/hybridteam.yaml
   helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" upgrade --install hybridteam-rancher charts/hybridteam-rancher -n cattle-ui-plugin-system
   ```

3. Use a Rancher session that can install Factory workloads. In Factory 2.4.0, the native page recognizes a global administrator or a directly bound owner of the management cluster. Grant task permissions separately in the downstream Rancher project. The workflow defaults to `hybridteam-demo`. Choose an existing namespace in the intended project. [Factory access checks](https://github.com/SUSE/aif/blob/f018b7618828d4010e16f7a8bc8aef8b503a0e1e/ui/pkg/aif-ui/utils/access.ts)

4. In Rancher, open **SUSE AI Factory → Blueprints**, choose the **HybridTeam** catalog, select **HybridTeam v0.3.9** and click **Install**. In the wizard, enter the instance name, choose **Fleet Bundle** and the downstream cluster. In **Configuration**, review `hybridteam-catalog` and its workflow values. Review the target and submit. The catalog release installs in `hybridteam-system`.

5. Open **SUSE AI Factory → Workloads** and inspect the workload's component and target status. On the target, enter **Cluster Explorer → HybridTeam** and choose the project namespace. [Review a managed task](../../docs/product.md) · [Check the CI fixture](../../lab/README.md#compare-two-ci-report-sources)

To select a different Ollama model for task elicitation, set the project model name, manifest digest and endpoint in the workflow values. [Intake configuration](../../docs/elicitation.md#choose-an-intake-model)

The equivalent [AIWorkload example](aiworkloads/hybridteam-project.yaml) uses the default `local` target. Set `spec.targetClusters` to the Rancher cluster ID to install on a downstream cluster. The `hybridteam-catalog` Helm release is separate from the model and execution services.

## Migrate an existing project

1. Check which catalog versions existing Blueprints and workloads still require, including any rollback plans. Older packages live in `deploy/ai-factory/releases/` in the full Git checkout. The current CI distribution excludes these packages. They can reference vulnerable images. Operators are responsible for reviewing the historical charts, scanning their images and approving any exceptions before use.
2. If a workload still depends on 0.3.8, use `python3 tools/serve_charts.py --legacy-catalog 0.3.8 > "$chart_repository"` in step 2 above. Repeat `--legacy-catalog` for each required catalog version in that command. Apply the same manifest to both clusters and register the new Blueprint. Keep any separately pinned historical Rancher charts in your own repository.
3. Follow the [schema and admission upgrade procedure](../../docs/catalog.md#install-the-catalog-and-upgrade-its-schema) on the target. Apply the [EngineeringTask schema](../../charts/hybridteam-catalog/crds/engineeringtasks.yaml) before upgrading the controller or either client. In **SUSE AI Factory → Workloads**, select **Upgrade**, choose **v0.3.9**, review the values and confirm. Check the [upgrade notes](../../docs/catalog.md#scope-for-engineering-work) before running existing plans. Completed tasks retain their recorded revisions.
4. Verify the component and target status and the image digests in the running workloads. Once no workload or rollback depends on an older catalog, regenerate and apply the repository on both clusters without the corresponding `--legacy-catalog` flag.

## Runtime foundation prerequisites

- Substrate 1.0.0 and kagent 1.0.1 require PostgreSQL 15 or later. Apply the [kagent database setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#postgresql) and [Substrate schema](https://github.com/kagent-dev/substrate/blob/v1.0.0/pkg/postgressetup/setup.sql).
- In `kagent`, create Secrets `kagent-postgres-owner` and `kagent-postgres-readwrite`. In `ate-system`, create `substrate-postgres-owner` and `substrate-postgres-readwrite`. The respective keys are `ownerConnectionString` and `readWriteConnectionString`.
- Set up Substrate certificate pools, JWT keys and trust bundles. The manifests use the `cluster.local` trust domain. [Identity setup](https://github.com/kagent-dev/kagent/blob/v1.0.1/helm/README.md#set-up-certificates-and-identity)
- Provide `ate-system/rustfs-credentials` with `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` matching the Substrate chart values. Configure the project's model provider and credentials in `kagent`.

## Install the 0.1.0 runtime foundation

This historical setup requires the [migration checks](#migrate-an-existing-project) and a full Git checkout. Run from the repository root. In a split-cluster deployment, use a trusted Helm repository reachable from both clusters and set its URL in the HybridTeam ClusterRepo. The SHA-256 digest of `releases/hybridteam-catalog-0.1.0.tgz` is `d9cbf236709f5aac3f9e54af9d60d015b2029cb570179b7ebea142b400853d26`.

```sh
kubectl apply -f deploy/ai-factory/prerequisites/namespaces.yaml
kubectl apply -f deploy/ai-factory/repositories/upstream-clusterrepos.yaml
python3 tools/serve_charts.py --legacy-catalog 0.1.0 | kubectl apply --server-side -f -
kubectl apply -f deploy/ai-factory/repositories/hybridteam-catalog-clusterrepo.yaml
kubectl apply -f deploy/ai-factory/blueprints/hybridteam-dependencies-0.1.0.yaml
kubectl apply -f deploy/ai-factory/blueprints/hybridteam-0.1.0.yaml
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
