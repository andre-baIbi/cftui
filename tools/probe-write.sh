#!/usr/bin/env bash
# Write probe for cftui V2 — runs only in the sandbox project z_old_1.
#
# Question: when cftui changes one variable, it must resend the whole pipeline, and the
# existing secrets go back as "*****". Does Codefresh keep the stored secret, or does it
# save "*****" as the new value?
#
# The probe answers it on one pipeline of z_old_1:
#   1. add a temporary encrypted variable CFTUI_PROBE_SECRET with a random value
#   2. read the pipeline back (the value comes as *****) and resend it unchanged
#   3. read the probe variable decrypted: KEPT if it still has the random value, LOST if not
#   4. remove the probe variable
#
# Usage:
#   tools/probe-write.sh                         # picks a pipeline of z_old_1 by itself
#   tools/probe-write.sh --pipeline z_old_1/<name>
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
if [[ -n "$PIPELINE" && "$PIPELINE" != "$SANDBOX_PROJECT/"* ]]; then
  echo "refused: only pipelines of the sandbox project $SANDBOX_PROJECT" >&2; exit 2
fi
command -v jq >/dev/null || { echo "jq is required (sudo apt install jq)" >&2; exit 2; }
[[ -f "$TOKEN_FILE" ]] || { echo "token file not found: $TOKEN_FILE" >&2; exit 2; }

HDR="$(mktemp)"
cleanup() { shred -u "$HDR" 2>/dev/null || rm -f "$HDR"; }
trap cleanup EXIT
printf 'Authorization: %s\n' "$(tr -d '\r\n\357\273\277' < "$TOKEN_FILE")" > "$HDR"
mkdir -p "$OUT" && chmod 700 "$OUT"

api() {  # api METHOD PATH [BODY_FILE] -> prints the HTTP code; body in $OUT/last.json
  local method="$1" path="$2" body="${3:-}"
  local args=(-sS -X "$method" -H @"$HDR" -o "$OUT/last.json" -w '%{http_code}')
  [[ -n "$body" ]] && args+=(-H 'Content-Type: application/json' --data-binary @"$body")
  curl "${args[@]}" "$B$path"
}
encrypted_count() { jq '[.spec.variables // [] | .[] | select(.encrypted == true)] | length' "$1"; }

# -- pick the pipeline -------------------------------------------------------------
if [[ -z "$PIPELINE" ]]; then
  code=$(api GET "/projects/name/$SANDBOX_PROJECT")
  [[ "$code" == 200 ]] || { echo "project $SANDBOX_PROJECT not found (HTTP $code)" >&2; exit 1; }
  PROJECT_ID=$(jq -r '.id // ._id' "$OUT/last.json")
  code=$(api GET "/pipelines?projectId=$PROJECT_ID&limit=100")
  [[ "$code" == 200 ]] || { echo "could not list pipelines (HTTP $code)" >&2; exit 1; }
  # Prefer a pipeline without encrypted variables: then a LOST result damages nothing.
  PIPELINE=$(jq -r '[.docs // . | .[] | select(([.spec.variables // [] | .[] |
      select(.encrypted == true)] | length) == 0)][0].metadata.name // empty' "$OUT/last.json")
  if [[ -z "$PIPELINE" ]]; then
    PIPELINE=$(jq -r '(.docs // .)[0].metadata.name // empty' "$OUT/last.json")
  fi
  [[ -n "$PIPELINE" ]] || { echo "project $SANDBOX_PROJECT has no pipelines" >&2; exit 1; }
  [[ "$PIPELINE" == "$SANDBOX_PROJECT/"* ]] || { echo "unexpected pipeline $PIPELINE" >&2; exit 1; }
fi
ENC="$(jq -rn --arg n "$PIPELINE" '$n|@uri')"

code=$(api GET "/pipelines/$ENC")
[[ "$code" == 200 ]] || { echo "pipeline $PIPELINE not found (HTTP $code)" >&2; exit 1; }
cp "$OUT/last.json" "$OUT/backup.json"

echo "Pipeline: $PIPELINE"
echo "The probe adds a temporary variable to it and removes it at the end."
others=$(encrypted_count "$OUT/backup.json")
if [[ "$others" != 0 ]]; then
  echo "WARNING: this pipeline has $others encrypted variable(s). If the result is LOST,"
  echo "their values are replaced by '*****' and must be set again."
fi
read -r -p "Type $SANDBOX_PROJECT to continue: " answer
[[ "$answer" == "$SANDBOX_PROJECT" ]] || { echo "aborted"; exit 1; }

# -- the probe ---------------------------------------------------------------------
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
rm -f "$OUT/last.json"  # held decrypted values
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
