#!/usr/bin/env bash
# Safe, GET-only probes of the Codefresh Classic API (research report section 5).
# The key is read from the token file into a temporary 0600 header file and never
# appears in argv, shell history or output. Mutating endpoints are never called.
#
# Usage: tools/probe.sh [--pipeline-id <24-hex id>] [--build-id <24-hex id>]
set -euo pipefail
umask 077

TOKEN_FILE="${CFTUI_TOKEN_FILE:-$HOME/.config/cftui/token}"
OUT="probes-out"
B="https://g.codefresh.io/api"
PIPELINE_ID=""
BUILD_ID=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pipeline-id) PIPELINE_ID="$2"; shift 2 ;;
    --build-id) BUILD_ID="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

command -v curl >/dev/null || { echo "curl is required" >&2; exit 2; }
command -v jq >/dev/null || { echo "jq is required (sudo apt install jq)" >&2; exit 2; }
[[ -f "$TOKEN_FILE" ]] || { echo "token file not found: $TOKEN_FILE" >&2; exit 2; }

HDR="$(mktemp)"
cleanup() { shred -u "$HDR" 2>/dev/null || rm -f "$HDR"; }
trap cleanup EXIT
printf 'Authorization: %s\n' "$(tr -d '\r\n\357\273\277' < "$TOKEN_FILE")" > "$HDR"

mkdir -p "$OUT" && chmod 700 "$OUT"

# get NAME PATH_AND_QUERY — GET only, API host only.
get() {
  local name="$1" path="$2"
  case "$path" in
    *rebuild*|*pending-approval*|*decrypt*|*terminate*|*/run/*) echo "refused: $path" >&2; return 1 ;;
  esac
  local code
  code=$(curl -sS -G -H @"$HDR" -o "$OUT/$name.json" -D "$OUT/$name.headers" \
    -w '%{http_code} %{size_download}B %{time_total}s' "$B$path") || code="curl-error"
  sed -i -E 's/^(authorization|set-cookie):.*/\1: [REDACTED]/I' "$OUT/$name.headers"
  printf '%-14s %-48s %s\n' "$name" "${path%%\?*}" "$code"
}

shape() { jq -c "$2" "$OUT/$1.json" 2>/dev/null || echo "(not JSON)"; }

echo "== identity and key"
get P1-user "/user"
shape P1-user '{userName, activeAccountName}'
KEY_ID="$(sed -n 's/^Authorization: \([0-9a-f]\{24\}\)\..*/\1/p' "$HDR")"
if [[ -n "$KEY_ID" ]]; then
  get P2-key "/auth/key/$KEY_ID"
  shape P2-key '{scopes}'
fi

echo "== shapes"
get P3-projects "/projects?limit=5"
shape P3-projects 'if type=="array" then "array" else keys end'
get P5-pipelines "/pipelines?limit=5"
shape P5-pipelines 'keys, ((.docs // [])[0].metadata | keys? // [])'
get P7-workflow "/workflow?limit=5&page=1"
shape P7-workflow '.workflows | keys?, ((.docs // [])[0] | keys?)'

echo "== paging (compare IDs between pages)"
get P8-page1 "/workflow?limit=25&page=1"
get P8-page2 "/workflow?limit=25&page=2"
jq -r '.workflows.docs[].id' "$OUT/P8-page1.json" "$OUT/P8-page2.json" 2>/dev/null \
  | sort | uniq -d | sed 's/^/duplicate id: /' || true

echo "== filters"
get P9-status "/workflow?limit=25&status=error"
shape P9-status '[.workflows.docs[].status] | unique'
if [[ -n "$PIPELINE_ID" ]]; then
  get P9-pipeline "/workflow?limit=25&pipeline=$PIPELINE_ID"
  shape P9-pipeline '[.workflows.docs[] | (.serviceId // .pipeline)] | unique'
  get P9-two-ids "/workflow?limit=25&pipeline=$PIPELINE_ID&pipeline=$PIPELINE_ID"
fi

BUILD_ID="${BUILD_ID:-$(jq -r '.workflows.docs[0].id // empty' "$OUT/P7-workflow.json" 2>/dev/null)}"
if [[ -n "$BUILD_ID" ]]; then
  echo "== build $BUILD_ID"
  get P10-build "/builds/$BUILD_ID"
  shape P10-build 'keys'
  get P11-steps "/workflow/$BUILD_ID/context-revision"
  shape P11-steps '.[-1].context.stepsMetadata | keys?'
  PROGRESS_ID="$(jq -r '.progress // empty' "$OUT/P10-build.json" 2>/dev/null)"
  if [[ -n "$PROGRESS_ID" ]]; then
    get P12-progress "/progress/$PROGRESS_ID"
    # Never print the signed URL itself: only its type and host.
    shape P12-progress '.location | {type, host: ((.url // "") | split("/")[2])}'
  fi
fi

echo "== headers"
get P16-etag "/pipelines?limit=1"
grep -i -E '^(etag|last-modified|retry-after|x-ratelimit|cf-ray):' "$OUT/P16-etag.headers" || echo "no caching or rate-limit headers"

echo
echo "Raw responses are in $OUT/ (may contain account data — do not share as-is)."
