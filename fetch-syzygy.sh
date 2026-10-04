#!/bin/bash
# Fetch the 3-4-5 man Syzygy tablebases into ~/chess/tablebases, then restart
# the OpenBench worker so it reports them (workloads that require 5-man EGTB,
# e.g. datagen with tablebase adjudication, are only given to hosts that have them).
#
# Usage: fetch-syzygy.sh            (safe to re-run: complete files are skipped)
# Env:   SYZYGY_DIR (default ~/chess/tablebases), SYZYGY_JOBS (parallel downloads, default 8)
set -euo pipefail

LIST_URL="https://syzygy-tables.info/download.txt?source=lichess&max-pieces=5"
DIR="${SYZYGY_DIR:-$HOME/chess/tablebases}"
JOBS="${SYZYGY_JOBS:-8}"
WORKER="$(dirname "$(readlink -f "$0")")/ob-worker.sh"

mkdir -p "$DIR"
cd "$DIR"

list="$(mktemp)"
trap 'rm -f "$list"' EXIT
curl -sfL --retry 5 "$LIST_URL" -o "$list"
total=$(grep -c '^https://' "$list")
echo "fetching $total tablebase files into $DIR ($JOBS at a time)"

# Each file is downloaded to <name>.part and renamed when complete, so an
# interrupted run never leaves a truncated table behind.
fetch() {
    url="$1"
    name="${url##*/}"
    [ -s "$name" ] && return 0
    if curl -sfL --retry 5 --retry-delay 5 -o "$name.part" "$url"; then
        mv "$name.part" "$name"
    else
        rm -f "$name.part"
        echo "failed: $url" >&2
        return 1
    fi
}
export -f fetch
grep '^https://' "$list" | xargs -P "$JOBS" -I{} bash -c 'fetch "$1"' _ {} || true

have=0
while read -r url; do
    [ -s "${url##*/}" ] && have=$((have + 1))
done < <(grep '^https://' "$list")
echo "$have of $total files present ($(du -sh . | cut -f1))"
if [ "$have" -ne "$total" ]; then
    echo "incomplete: re-run to fetch the missing files (worker not restarted)" >&2
    exit 1
fi

if [ -x "$WORKER" ]; then
    "$WORKER" restart
else
    echo "tablebases complete; restart the OpenBench worker to pick them up ($WORKER not found)"
fi
