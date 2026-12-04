#!/bin/sh
# LomboIdle against a THROWAWAY Jellyfin 12.4 with test accounts. Never point it at your own server.
# Needs docker and python3 3.12+. Data goes to $LF_SCRATCH (a new temporary folder by default). Cleans up on exit.
# Port: $LF_PORT (default 18104).
set -eu
cd "$(dirname "$0")/../.."
root=$PWD
s=${LF_SCRATCH:-$(mktemp -d)}
port=${LF_PORT:-18104}
rm -rf "$s/jf"; mkdir -p "$s/jf/config" "$s/jf/cache" "$s/data"
cleanup() { docker rm -f lf-idle-jellyfin >/dev/null 2>&1 || true; docker network rm lf-idle-net >/dev/null 2>&1 || true; }
cleanup; trap cleanup EXIT
docker network create lf-idle-net >/dev/null
docker run -d --name lf-idle-jellyfin --network lf-idle-net --network-alias jellyfin --cpus 1 --memory 768m \
  -p "127.0.0.1:$port:8096" --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$s/jf/config:/config" -v "$s/jf/cache:/cache" "${JELLYFIN_IMAGE:-jellyfin/jellyfin:12.4}" >/dev/null
export LF_SCRATCH="$s" LF_PORT="$port" PYTHONPATH="$root/src"
python3 "$root/test/real-jellyfin/check.py"
# The image itself: build it and run doctor inside it against the same Jellyfin.
docker build -q -t lf-idle:test . >/dev/null
docker run --rm --network lf-idle-net --user "$(id -u):$(id -g)" -v "$s/data:/data" \
  -e LOMBO_IDLE_JELLYFIN_URL=http://jellyfin:8096 -e "LOMBO_IDLE_JELLYFIN_API_KEY=$(cat "$s/key")" lf-idle:test doctor
