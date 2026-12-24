#!/bin/bash
# Run from a checkout with the optional lab dependencies. No published ports or shared database.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
if [[ ! "${1:-}" = /* ]]; then
    echo 'Expected an absolute path to the directory containing both pinned E5 artifacts.' >&2
    exit 2
fi
export KUBECONFIG=/dev/null PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unset PGHOSTADDR PGHOST PGSERVICE PGSERVICEFILE PGOPTIONS PGPORT PGUSER PGDATABASE PGPASSWORD
image=docker.io/pgvector/pgvector@sha256:1d533553fefe4f12e5d80c7b80622ba0c382abb5758856f52983d8789179f0fb
HT_TRIAL_SOCKET=$(mktemp -d /tmp/ht-search.XXXXXXXX)
export HT_TRIAL_SOCKET
cid=
# shellcheck disable=SC2329 # Called by the EXIT trap.
cleanup() {
    if [[ -n "$cid" ]]; then podman stop --ignore -t 10 "$cid" >/dev/null; fi
    rmdir "$HT_TRIAL_SOCKET"
}
trap cleanup EXIT
cid=$(podman run --pull=never --detach --rm --network=none --userns=keep-id:uid=999,gid=999 \
    --user=999:999 --read-only --tmpfs /var/lib/postgresql/data:rw,size=500m,mode=1777 \
    --volume "$HT_TRIAL_SOCKET:/socket:Z" --entrypoint /bin/sh "$image" -ec '
        export PGDATA=/var/lib/postgresql/data/disposable
        initdb --username=postgres --encoding=UTF8 --locale=C.UTF-8 --auth-local=trust --auth-host=reject >/dev/null
        exec postgres -c listen_addresses="" -c unix_socket_directories=/socket \
          -c unix_socket_permissions=0700 -c shared_buffers=32MB')
for _ in {1..120}; do
    if [[ -S "$HT_TRIAL_SOCKET/.s.PGSQL.5432" ]] && podman exec "$cid" pg_isready -h /socket -U postgres -q; then
        "${STUDIO_PYTHON:-.venv/bin/python}" -B -m lab.retrieval.run "$@"
        exit 0
    fi
    sleep 0.2
done
echo 'Temporary PostgreSQL startup failed.' >&2
podman logs "$cid" >&2
exit 1
