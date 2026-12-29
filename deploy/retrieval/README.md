# Project retrieval on Kubernetes

The optional [chart](chart/values.yaml) runs the [search API](../../workspace/hybridteam_workspace/retrieval_service.py) once per project namespace. It creates only a Deployment and a [ClusterIP Service](https://kubernetes.io/docs/concepts/services-networking/service/#type-clusterip). Studio supplies the authorized documents for each call. The service needs no Kubernetes API access.

## Build and check

From the repository root, build the Python 3.12 image and render the chart tests with Helm and PyYAML. Only the build fetches packages. The image contains the service and its pinned dependencies. Model files stay outside it.

```sh
docker build -f deploy/retrieval/Containerfile -t hybridteam-retrieval:local .
python3 -B deploy/retrieval/test_chart.py
```

## Configure one project

Use an existing namespace and a project-specific Secret with a `token` key containing 32–512 printable ASCII characters without whitespace. Supply its name in `existingSecret`. Set `RETRIEVAL_IMAGE` to the full registry reference with an approved `@sha256:` digest. The chart is disabled by default.

```sh
helm template retrieval deploy/retrieval/chart --namespace "$PROJECT_NAMESPACE" \
  --set enabled=true --set-string image="$RETRIEVAL_IMAGE" \
  --set-string existingSecret="$PROJECT_SECRET" --set-string local.claimName="$WEIGHTS_PVC"
```

Choose one encoder before installation.

- **Local ONNX.** Mount the existing PVC read-only. UID 65532 must be able to read `model.onnx` and `tokenizer.json` at its root. For the default `BAAI/bge-m3`, include `model.onnx_data` too. Set `local.model=intfloat/multilingual-e5-small` to use the smaller E5 encoder. Startup verifies [the pinned hashes](../../workspace/hybridteam_workspace/retrieval_encoder.py). Size `resources.requests` and `resources.limits` for the model and expected batch size.
- **Remote BGE-M3.** Replace the PVC option with `--set-string embeddings.url=http://bge.models.svc:8080/v1/embeddings,embeddings.revision="$BGE_REVISION"`. The operator pins the served revision. The endpoint receives queries and searchable passages and must return model `BAAI/bge-m3`. If required, set `embeddings.existingSecret` to a separate Secret with a `token` key. The `/healthz` probes check the API process. A provider outage can yield degraded lexical results.

## Connect Studio

The service speaks HTTP. Use the cluster's encrypted service network and restrict callers to the intended Studio workloads. Set these variables on the Studio backend.

| Variable | Source |
| --- | --- |
| `HYBRIDTEAM_RETRIEVAL_PROJECT` | Exact project namespace |
| `HYBRIDTEAM_RETRIEVAL_URL` | `http://hybridteam-retrieval.<namespace>.svc:8080` (the client appends `/v1/search`) |
| `HYBRIDTEAM_RETRIEVAL_TOKEN` | Same project token via `secretKeyRef` in Studio's namespace |

Restart both consumers after rotating the [Secret supplied through environment variables](https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/).
