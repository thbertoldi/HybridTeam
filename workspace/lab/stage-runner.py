"""Stage a local-only Linux lab image using the installed, trusted Studio toolchain."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tools"))
from ephemeral_kube import TrialError
from evidence_build import prepare_studio


def copy(source, target):
    out = tree / target.lstrip("/")
    out.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, out, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git", ".env*"))
    else:
        shutil.copyfile(source, out)
        out.chmod(0o755 if os.access(source, os.X_OK) else 0o644)


def runtime(binary):
    result = subprocess.run(["ldd", str(binary)], capture_output=True, text=True, check=True)
    if "not found" in result.stdout:
        raise SystemExit("Missing Linux runtime library")
    for soname, file in re.findall(r"(?:(\S+) => )?(/[^\s]+) \(", result.stdout):
        if file.startswith(("/lib", "/usr/lib")) and ".." not in Path(file).parts:
            copy(Path(file), "/lib64/" + Path(soname or file).name)


if sys.version_info[:2] != (3, 12) or sys.platform != "linux":
    raise SystemExit("Use the Studio CPython 3.12 environment on Linux.")
parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
parser.add_argument("destination", type=Path)
parser.add_argument("--revision", required=True, help="Full Git commit ID of the reviewed local HEAD.")
args = parser.parse_args()
dest = args.destination.resolve()
dest.mkdir(mode=0o700)
tree = dest / "rootfs"
try:
    source = prepare_studio(root, args.revision, tree / "workspace")
except TrialError as exc:
    raise SystemExit(str(exc)) from None
chrome = Path(os.environ["CHROMIUM_EXECUTABLE_PATH"]).resolve()
node = Path(shutil.which("node")).resolve()
python = Path(sys.executable).resolve()
modules = root / "tests/rancher-ui/node_modules"
for name in ("playwright", "playwright-core"):
    copy(modules / name, "tests/rancher-ui/node_modules/" + name)
copy(chrome.parent, "chromium")
copy(node, "bin/node")
copy(python, "python/bin/python3.12")
copy(Path(sys.base_prefix) / "lib/libpython3.12.so.1.0", "python/lib/libpython3.12.so.1.0")
copy(Path(sys.base_prefix) / "lib/python3.12", "python/lib/python3.12")
copy(Path(sys.prefix) / "lib/python3.12/site-packages", "packages")
for file in [chrome, python, node, *tree.glob("packages/**/*.so"), *tree.glob("python/**/*.so")]:
    runtime(file)
for name in ["libnssckbi.so", "libsoftokn3.so", "libfreeblpriv3.so"]:
    file = Path("/usr/lib64") / name
    copy(file, "/lib64/" + name)
    runtime(file)
for face in ("DejaVuSans", "DejaVuSans-Bold"):
    copy(Path("/usr/share/fonts/truetype") / (face + ".ttf"), "fonts/" + face + ".ttf")
(tree / "etc").mkdir(exist_ok=True)
(tree / "etc/fonts.conf").write_text(
    "<fontconfig><dir>/fonts</dir><cachedir>/tmp/fonts</cachedir></fontconfig>"
)
(tree / "etc/passwd").write_text("runner:x:65532:65532:runner:/tmp:/bin/false\n")
(tree / "tmp").mkdir()
(tree / "tmp").chmod(0o1777)
(dest / "Dockerfile").write_text(f"""FROM scratch
LABEL org.opencontainers.image.revision="{args.revision}"
COPY rootfs /
ENV HOME=/tmp FONTCONFIG_FILE=/etc/fonts.conf PYTHONPATH=/packages LD_LIBRARY_PATH=/python/lib:/lib64:/usr/lib64
ENV CHROMIUM_EXECUTABLE_PATH=/chromium/chrome-headless-shell STUDIO_PYTHON=/python/bin/python3.12
USER 65532:65532
ENTRYPOINT ["/bin/node", "/workspace/lab/runner-job.cjs"]
""")
print(source["build"])
