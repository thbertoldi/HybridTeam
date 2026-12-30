# Project retrieval on Kubernetes

The optional [chart](chart/values.yaml) runs the [search API](../../workspace/hybridteam_workspace/retrieval_service.py) once per project namespace. It creates only a Deployment and a [ClusterIP Service](https://kubernetes.io/docs/concepts/services-networking/service/#type-clusterip). Studio supplies the authorized documents for each call. The service needs no Kubernetes API access.

## Build and check

From the repository root, verify the pinned Wolfi image index with Cosign, build for the host architecture (`linux/amd64` or `linux/arm64`) and scan the result with Trivy. The chart tests require Helm and PyYAML.

```sh
set -eu
base=$(awk '$1 == "FROM" {print $2; exit}' deploy/retrieval/Containerfile)
cosign verify --certificate-oidc-issuer=https://token.actions.githubusercontent.com \
  --certificate-identity=https://github.com/chainguard-images/images/.github/workflows/release.yaml@refs/heads/main "$base"
docker build -f deploy/retrieval/Containerfile -t hybridteam-retrieval:local .
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --entrypoint /usr/bin/python hybridteam-retrieval:local \
  -c 'import onnxruntime, tokenizers, hybridteam_workspace.retrieval_service'
trivy image --image-src docker --ignorefile /dev/null --scanners vuln,secret \
  --detection-priority comprehensive --exit-code 1 hybridteam-retrieval:local
python3 -B deploy/retrieval/test_chart.py
```

The build checks Wolfi's signed repository index and the SHA-256 of every APK before offline installation. It installs only hashed Python 3.12 wheels from [requirements.lock](requirements.lock). The final image keeps the APK database and Python package metadata. It has no shell or installed package manager. Python's bundled pip wheel remains available to scanners. Model files stay outside the image.

### Refresh the operating system pins

After changing the Wolfi index digest, repeat the Cosign check above. Generate candidate locks from that verified `$base` for both architectures. The following command only downloads packages into disposable containers.

```sh
for arch in x86_64 aarch64; do
  docker run --rm "$base" sh -ec '
    mkdir -p /rootfs/etc/apk/cache
    cp -r /etc/apk/keys /etc/apk/repositories /rootfs/etc/apk/
    apk --root /rootfs --arch "$1" --initdb add >&2
    apk --root /rootfs --arch "$1" cache download \
      wolfi-baselayout ca-certificates-bundle python-3.12 libstdc++ >&2
    cd /rootfs/etc/apk/cache
    sha256sum *.apk
  ' sh "$arch" > "deploy/retrieval/wolfi-$arch.sha256.new"
done
```

Review the package names, versions and hashes before replacing each `.sha256` file with its `.new` candidate. Rebuild and scan both architectures. If a pinned package leaves the repository index, refresh the pins or restore it from a trusted mirror.

## Import a verified distribution

[Verify the provenance and checksums](../../docs/supply-chain.md#verify-a-download) before loading the image. Run `docker load --input clear-to-humans-retrieval-linux-amd64.tar.gz` and compare the loaded image's local Docker ID with `RETRIEVAL_IMAGE_ID`. An operator with publish permission can tag the loaded image for the project registry and push it there. Record the manifest digest returned by that registry. Use the complete registry reference with this manifest digest in the chart. The local Docker ID identifies the image configuration and does not supply a registry reference.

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
