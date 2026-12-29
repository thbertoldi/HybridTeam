#!/usr/bin/env bash
# Exercise the committed snapshot and then run it without the build tools or project configuration.
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python=$(uv --no-config python find --offline 3.12)
preview=$tmp/'studio preview'
"$root/tools/package-preview.sh" "$tmp/default"
test ! -e "$tmp/default/COMPATIBILITY.json"
test "$(wc -l < "$tmp/default/SHA256SUMS")" -eq 6
"$root/tools/package-preview.sh" --with-studio "$preview"
if "$root/tools/package-preview.sh" --with-studio "$preview"; then
    echo 'Overwrote an existing preview' >&2
    exit 1
fi

cd "$preview"
if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
cmp REVISION "$tmp/default/REVISION"
tar -xzf hybridteam-studio-*.tar.gz
bundle=(hybridteam-studio-*/)
cmp REVISION "${bundle[0]}REVISION"
cmp COMPATIBILITY.json "${bundle[0]}COMPATIBILITY.json"
"$python" -ISB - "${bundle[0]}" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
metadata = json.loads(Path("COMPATIBILITY.json").read_text())
studio = metadata["studio"]
assert metadata["revision"] == Path("REVISION").read_text().strip()
assert studio["archive"] == bundle.name + ".tar.gz"
assert len(metadata["charts"]) == 3
for name, chart in metadata["charts"].items():
    assert chart["archive"] == f"{name}-{chart['version']}.tgz"
    assert Path(chart["archive"]).is_file()
for path in ("uv.lock", "ui/package-lock.json"):
    assert hashlib.sha256((bundle / path).read_bytes()).hexdigest() == studio["lockSHA256"][path]
assert (bundle / "hybridteam_workspace/component_review.py").is_file()
assert (bundle / "hybridteam_workspace/task_scope.py").is_file()
assert not any(p.is_symlink() or p.name in {".venv", "node_modules", "lab", "workspace.sqlite3", "workspace.key"}
               for p in bundle.rglob("*"))
PY

mkdir "$tmp/empty"
run_smoke() {
    env -i PATH=/usr/bin:/bin STUDIO_PYTHON="$python" HOME="$tmp/empty" TMPDIR="$tmp/empty" \
        HT_DATA="$tmp/unused" HT_SOURCES="$tmp/unused.json" HT_STATIC="$tmp/unused" \
        "${bundle[0]}studio" smoke
}
run_smoke
test ! -e "$tmp/unused"
test -z "$(ls -A "$tmp/empty")"
scripts=("${bundle[0]}"ui/dist/assets/*.js)
printf '\n' >> "${scripts[0]}"
if run_smoke > "$tmp/damaged.log" 2>&1; then
    echo 'Smoke accepted damaged JavaScript' >&2
    exit 1
fi
grep -q 'Unexpected content for /assets/' "$tmp/damaged.log"
echo 'Preview layout, checksums, isolated Studio and asset corruption checks passed.'
