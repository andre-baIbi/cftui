#!/usr/bin/env bash
# Write probe for cftui V2 — runs only in the sandbox project z_old_1.
#
# Question: a change to a pipeline must resend the whole pipeline, and the existing secrets
# go back as "*****". Does Codefresh keep the stored secret, or does it save "*****" as the
# new value? Result on 2026-12-02: it saves "*****" (LOST), see ADR 0005.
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
#   tools/probe-write.sh --cleanup               # removes a leftover CFTUI_PROBE_SECRET
set -euo pipefail
umask 077

SANDBOX_PROJECT="z_old_1"
TOKEN_FILE="${CFTUI_TOKEN_FILE:-$HOME/.config/cftui/token}"
OUT="probes-out/write"
B="https://g.codefresh.io/api"
PIPELINE=""
CLEANUP=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pipeline) PIPELINE="$2"; shift 2 ;;
    --cleanup) CLEANUP=1; shift ;;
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
why() {  # the API's error message of the last response, if any
  jq -r '.message // .error // empty' "$OUT/last.json" 2>/dev/null | head -c 300
}
# Remove the probe variable from a FRESH copy: a PUT with a stale copy is refused because
# the pipeline revision changed in between.
remove_probe_variable() {
  local code
  code=$(api GET "/pipelines/$ENC")
  [[ "$code" == 200 ]] || { echo "GET $code $(why)"; return 1; }
  jq '.spec.variables = [(.spec.variables // [])[] | select(.key != "CFTUI_PROBE_SECRET")]' \
     "$OUT/last.json" > "$OUT/restore.json"
  code=$(api PUT "/pipelines/$ENC" "$OUT/restore.json")
  if [[ "$code" == 200 ]]; then echo "PUT $code"; else echo "PUT $code $(why)"; return 1; fi
}

# -- cleanup mode: remove a leftover probe variable from every pipeline of z_old_1 ------
if [[ "$CLEANUP" == 1 ]]; then
  code=$(api GET "/projects/name/$SANDBOX_PROJECT")
  [[ "$code" == 200 ]] || { echo "project $SANDBOX_PROJECT not found (HTTP $code)" >&2; exit 1; }
  PROJECT_ID=$(jq -r '.id // ._id' "$OUT/last.json")
  api GET "/pipelines?projectId=$PROJECT_ID&limit=100" >/dev/null
  mapfile -t LEFT < <(jq -r '(.docs // .)[] | select([.spec.variables // [] | .[] |
      select(.key == "CFTUI_PROBE_SECRET")] | length > 0) | .metadata.name' "$OUT/last.json")
  if [[ ${#LEFT[@]} == 0 ]]; then echo "nothing to clean: no pipeline has CFTUI_PROBE_SECRET"; exit 0; fi
  for PIPELINE in "${LEFT[@]}"; do
    [[ "$PIPELINE" == "$SANDBOX_PROJECT/"* ]] || continue
    ENC="$(jq -rn --arg n "$PIPELINE" '$n|@uri')"
    echo "remove CFTUI_PROBE_SECRET from $PIPELINE: $(remove_probe_variable || true)"
  done
  rm -f "$OUT/last.json" "$OUT/restore.json"
  exit 0
fi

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
code=$(api PUT "/pipelines/$ENC" "$OUT/step1.json")
echo "1/4 add encrypted probe variable:      PUT $code $( [[ $code == 200 ]] || why)"
[[ "$code" == 200 ]] || { echo "stopped: the first write failed; nothing was changed"; exit 1; }

code=$(api GET "/pipelines/$ENC"); cp "$OUT/last.json" "$OUT/masked.json"
shown=$(jq -r '.spec.variables[] | select(.key=="CFTUI_PROBE_SECRET") | .value' "$OUT/masked.json")
echo "2/4 read back (masked):                GET $code, value shown as '$shown'"

code=$(api PUT "/pipelines/$ENC" "$OUT/masked.json")
echo "3/4 resend unchanged (value '*****'):  PUT $code $( [[ $code == 200 ]] || why)"

code=$(api GET "/pipelines/$ENC?decryptVariables=true")
kept=$(jq -r '.spec.variables[] | select(.key=="CFTUI_PROBE_SECRET") | .value' "$OUT/last.json")
rm -f "$OUT/last.json"  # held decrypted values
if [[ "$kept" == "$SECRET" ]]; then RESULT="KEPT"; else RESULT="LOST"; fi
echo "4/4 secret after the masked resend:     $RESULT"

if ! removed=$(remove_probe_variable); then
  echo "    remove probe variable:             $removed"
  echo "    the probe variable is still there: run tools/probe-write.sh --cleanup"
else
  echo "    remove probe variable:             $removed"
fi

PID=$(jq -r '.metadata.id' "$OUT/backup.json")
echo "event triggers by pipeline id:         GET $(api GET "/hermes/triggers/pipeline/$PID")"
rm -f "$OUT/last.json" "$OUT/step1.json" "$OUT/restore.json"

echo
if [[ "$RESULT" == "KEPT" ]]; then
  echo "OK: Codefresh now keeps resent secrets. cftui still blocks writes to pipelines"
  echo "with encrypted variables (ADR 0005); report this result so that it can be revisited."
else
  echo "NOT OK: the resent '*****' replaced the secret. This is why cftui never writes"
  echo "pipelines with encrypted variables (ADR 0005)."
fi
