#!/usr/bin/env bash
# Write probe for cftui V2 — SANDBOX ONLY (project z_old_1).
#
# Checks what cftui needs before it may write pipelines that have encrypted variables:
#   1. a PUT that resends an encrypted value as "*****" keeps the stored secret
#   2. the event-triggers endpoint accepts the pipeline id
#
# It adds a temporary encrypted variable CFTUI_PROBE_SECRET to one pipeline of z_old_1,
# resends the pipeline unchanged, reads the variable back decrypted (only here, only for
# that probe variable), then removes it. The pipeline must have no other encrypted
# variables, so that a failed check cannot damage a real secret.
#
# Usage: tools/probe-write.sh --pipeline z_old_1/<name>
set -euo pipefail
umask 077

SANDBOX_PROJECT="z_old_1"
TOKEN_FILE="${CFTUI_TOKEN_FILE:-$HOME/.config/cftui/token}"
OUT="probes-out/write"
B="https://g.codefresh.io/api"
PIPELINE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pipeline) PIPELINE="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
[[ -n "$PIPELINE" ]] || { echo "usage: $0 --pipeline $SANDBOX_PROJECT/<name>" >&2; exit 2; }
[[ "$PIPELINE" == "$SANDBOX_PROJECT/"* ]] || {
  echo "refused: only pipelines of the sandbox project $SANDBOX_PROJECT" >&2; exit 2; }
command -v jq >/dev/null || { echo "jq is required (sudo apt install jq)" >&2; exit 2; }
[[ -f "$TOKEN_FILE" ]] || { echo "token file not found: $TOKEN_FILE" >&2; exit 2; }

HDR="$(mktemp)"
cleanup() { shred -u "$HDR" 2>/dev/null || rm -f "$HDR"; }
trap cleanup EXIT
printf 'Authorization: %s\n' "$(tr -d '\r\n\357\273\277' < "$TOKEN_FILE")" > "$HDR"
mkdir -p "$OUT" && chmod 700 "$OUT"

ENC="$(jq -rn --arg n "$PIPELINE" '$n|@uri')"
api() {  # api METHOD PATH [BODY_FILE] -> prints HTTP code, body in $OUT/last.json
  local method="$1" path="$2" body="${3:-}"
  local args=(-sS -X "$method" -H @"$HDR" -o "$OUT/last.json" -w '%{http_code}')
  [[ -n "$body" ]] && args+=(-H 'Content-Type: application/json' --data-binary @"$body")
  curl "${args[@]}" "$B$path"
}

echo "This changes the sandbox pipeline $PIPELINE (a temporary variable, then removed)."
read -r -p "Type $SANDBOX_PROJECT to continue: " answer
[[ "$answer" == "$SANDBOX_PROJECT" ]] || { echo "aborted"; exit 1; }

code=$(api GET "/pipelines/$ENC"); [[ "$code" == 200 ]] || { echo "GET pipeline: $code"; exit 1; }
cp "$OUT/last.json" "$OUT/backup.json"
others=$(jq '[.spec.variables // [] | .[] | select(.encrypted == true)] | length' "$OUT/backup.json")
if [[ "$others" != 0 ]]; then
  echo "refused: $PIPELINE already has $others encrypted variable(s). Use a pipeline without them."
  exit 1
fi

SECRET="probe-$(date +%s)-$RANDOM"
jq --arg s "$SECRET" '.spec.variables = ((.spec.variables // []) +
     [{"key":"CFTUI_PROBE_SECRET","value":$s,"encrypted":true}])' \
   "$OUT/backup.json" > "$OUT/step1.json"
echo "1/4 add encrypted probe variable:      PUT $(api PUT "/pipelines/$ENC" "$OUT/step1.json")"

code=$(api GET "/pipelines/$ENC"); cp "$OUT/last.json" "$OUT/masked.json"
shown=$(jq -r '.spec.variables[] | select(.key=="CFTUI_PROBE_SECRET") | .value' "$OUT/masked.json")
echo "2/4 read back (masked):                GET $code, value shown as '$shown'"

echo "3/4 resend unchanged (value '*****'):  PUT $(api PUT "/pipelines/$ENC" "$OUT/masked.json")"

code=$(api GET "/pipelines/$ENC?decryptVariables=true")
kept=$(jq -r '.spec.variables[] | select(.key=="CFTUI_PROBE_SECRET") | .value' "$OUT/last.json")
rm -f "$OUT/last.json"  # held a decrypted value
if [[ "$kept" == "$SECRET" ]]; then RESULT="KEPT"; else RESULT="LOST"; fi
echo "4/4 secret after the masked resend:     $RESULT"

jq '.spec.variables = [.spec.variables[] | select(.key != "CFTUI_PROBE_SECRET")]' \
   "$OUT/masked.json" > "$OUT/restore.json"
echo "    remove probe variable:             PUT $(api PUT "/pipelines/$ENC" "$OUT/restore.json")"

PID=$(jq -r '.metadata.id' "$OUT/backup.json")
echo "event triggers by pipeline id:         GET $(api GET "/hermes/triggers/pipeline/$PID")"
rm -f "$OUT/last.json" "$OUT/step1.json"

echo
if [[ "$RESULT" == "KEPT" ]]; then
  echo "OK: Codefresh keeps encrypted values resent as *****. To allow cftui to write"
  echo "pipelines and projects that have encrypted variables, add to ~/.config/cftui/config.toml:"
  echo
  echo "  [write]"
  echo "  masked_values_verified = true"
else
  echo "NOT OK: the resent '*****' replaced the secret. Keep masked_values_verified = false."
fi
