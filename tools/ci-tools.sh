#!/usr/bin/env bash
# Extract only checksum-verified, versioned Linux amd64 tools on an ephemeral build host.
set -euo pipefail
dest=${1:?choose an empty tool directory}
mkdir "$dest"
cd "$dest"
install_tool() {
    local url=$1 expected=$2 file=$3
    curl --proto '=https' --proto-redir '=https' --retry 3 -fsSL "$url" -o package.tgz
    printf '%s  package.tgz\n' "$expected" | sha256sum -c -
    tar -xzf package.tgz --to-stdout "$file" > "${file##*/}"
    chmod 755 "${file##*/}"
    rm package.tgz
}
install_tool https://get.helm.sh/helm-v4.3.3-linux-amd64.tar.gz \
    6cdf79e68da335e67f615c89c9ff090ff4733dbfef5ee8fd5f93ffbdd7460656 linux-amd64/helm
install_tool https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz \
    c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6 trivy
