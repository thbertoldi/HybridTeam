# Run the local Studio package

The optional Studio archive contains the compiled Vue client, the FastAPI application and its Python dependencies. It runs offline with a matching CPython 3.12 interpreter. The anonymous preview needs no account, cluster, provider settings or persistent data.

## Build from a checkout

Use Bash, Git, tar, Helm, a SHA-256 utility, Node.js 22.12 or later, npm, uv and an installed CPython 3.12. Choose a new output directory under an existing parent. The build uses committed `HEAD`, including its lockfiles. It never uses the checkout’s installed UI modules or virtual environment.

```sh
preview=$(mktemp -d)/packages
./tools/package-preview.sh --with-studio "$preview"
cd "$preview"
sha256sum -c SHA256SUMS
cat COMPATIBILITY.json
```

Use `shasum -a 256 -c SHA256SUMS` if needed. The original `./tools/package-preview.sh NEW_OUTPUT_DIRECTORY` still produces the source, three charts, license, revision and checksums without the Studio build tools.

The first Studio build can fetch the locked npm tarballs and Python wheels. With populated caches, set `UV_OFFLINE=1 npm_config_offline=true` on the build command to prohibit those downloads. Use `TMPDIR=/tmp` to place the working tree and temporary builds there. npm runs a clean install from `ui/package-lock.json`. uv checks `uv.lock` against the project, exports pinned requirements with hashes and installs wheels with hash verification. The build extracts the resulting archive and runs the smoke check before creating the output directory.

## Run without a checkout

Verify `SHA256SUMS` against a trusted copy before extraction. Check the platform and Python ABI in `COMPATIBILITY.json`. Use a matching host with a compatible C library and a POSIX shell. The archive includes native extensions but leaves the interpreter and system libraries to the host. The launcher accepts `STUDIO_PYTHON=/absolute/path/to/python3.12`, looks for `python3.12`, or locates a local interpreter with uv offline.

From the verified preview directory, extract into a fresh directory.

```sh
run=$(mktemp -d)
tar -xzf hybridteam-studio-*.tar.gz -C "$run"
cd "$run"/hybridteam-studio-*/
./studio smoke
./studio preview
```

Both commands bind an ephemeral port on `127.0.0.1`, create temporary SQLite storage, generate a disposable key and start the packaged API with an empty source list. They ignore project settings from the caller. The smoke checks `/healthz`, the HTML at `/`, the hashes of all compiled assets and HTTP 401 responses from `/api/session`, `/api/tasks` and `/api/catalog`. It then stops the server. The preview command repeats the checks and prints a local URL for the sign-in page. Sign-in is disabled in this mode. Press Ctrl+C to stop it.

## Configured operation

`./studio serve --port 18472` starts the real API on loopback with the packaged UI and the operator’s existing `HT_*` configuration. Use the project setup in `workspace/README.md` in the matching source archive. Set `HT_ORIGIN` to the exact browser origin, for example `http://127.0.0.1:18472`. Keep the project data directory, encryption key, source configuration and trust material outside this package. Use one server per project data directory. Configured startup resumes that project’s scheduler. Use `smoke` or `preview` for isolated checks.

## Verification limits

Run `./tests/studio-package.sh` from the checkout to check both preview layouts, extraction into a path with spaces, offline startup and detection of damaged JavaScript. The compatibility file identifies the source revision, chart archives and versions, Studio API and UI versions, lockfile hashes, build tools, runtime target and UI file hashes.

The Studio tarball normalizes file order, modes and timestamps. Toolchain, host and wheel selection can affect the bytes. Helm archives can also change between builds. Checksums detect changes against a trusted manifest and do not establish authorship. This local preview has no published version, container images, signatures or migration certification. Anonymous checks leave real sign-in, authorization, timers, upgrades and rollback untested.
