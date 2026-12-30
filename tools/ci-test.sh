#!/usr/bin/env bash
set -euo pipefail
export KUBECONFIG=/dev/null
export STUDIO_PYTHON="${STUDIO_PYTHON:-$PWD/workspace/.venv/bin/python}"
export PATH="${STUDIO_PYTHON%/*}:$PATH"
export HT_STUDIO_DIST="${HT_STUDIO_DIST:-$PWD/workspace/ui/dist}"
command -v bwrap >/dev/null
"$STUDIO_PYTHON" -B -m unittest discover -s tests
(cd workspace && "$STUDIO_PYTHON" -B -m unittest discover -s tests)
"$STUDIO_PYTHON" -B deploy/retrieval/test_chart.py
npm --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
npm --prefix tests/rancher-ui test
node --test --test-concurrency 2 workspace/lab/check-*.cjs
