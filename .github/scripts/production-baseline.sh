#!/usr/bin/env bash
# The database step of production-baseline.yml. CI runs this same script against disposable
# databases with the restricted collector role.
#
#   production-baseline.sh <dry-run|apply> [extra arguments for scripts.backend.baseline]
#
# Environment: MONITOR_DATABASE_URL, REPORT_DIR, CHECKPOINT, PROVENANCE and for apply CONFIRM.
# Exit codes: 0 passed, 2 not possible in this state, 3 refused, 4 database error, 5 unexpected.
set -euo pipefail
mode="${1:-}"
shift 1 || true
case "$mode" in
  dry-run|apply) ;;
  *) echo '::error::Tilstanden skal være dry-run eller apply.'; exit 64 ;;
esac
out="${REPORT_DIR:?REPORT_DIR mangler}"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
report="$out/baseline.json"
mkdir -p "$out"
rm -f "$report"
set +e
python -m scripts.backend.baseline --mode "$mode" --confirm "${CONFIRM:-}" \
  --checkpoint "${CHECKPOINT:?CHECKPOINT mangler}" --provenance "${PROVENANCE:?PROVENANCE mangler}" \
  --report "$report" "$@" > /dev/null
code=$?
set -e
if [[ ! -s "$report" ]] || ! jq -e 'type=="object"' "$report" > /dev/null 2>&1; then
  echo '::error::Rapporten baseline.json blev ikke skrevet. Se trinnets log.'
  echo 'Rapporten baseline.json mangler.' >> "$summary"
  exit 1
fi
jq -r --arg mode "$mode" '
  "Produktionsbaseline, " + $mode + ": "
  + (if .exit_code==0 then (if $mode=="apply" then "importeret og verificeret" else "klar til import" end)
     elif .not_ready then "ikke mulig: " + .not_ready
     elif .refused then "afvist: " + .refused
     elif .error then "fejl: " + .error else "ikke bestået" end),
  (if .provenance then "Checkpoint: " + .provenance.artifact + ", run " + (.provenance.run_id|tostring)
     + ", attempt " + (.provenance.run_attempt|tostring) + ", SHA-256 " + .provenance.sha256 else empty end),
  (if .checkpoint then "Før import: " + (.checkpoint.cases|tostring) + " sager, " + (.checkpoint.documents|tostring)
     + " dokumenter, " + (.checkpoint.versions|tostring) + " versioner, " + (.checkpoint.text_pages|tostring)
     + " tekstsider, " + (.checkpoint.runs|tostring) + " kørsler" else empty end),
  (if .database then "Database: TLS " + (.database.tls|tostring) + ", lineage " + (.database.state.lineage|tostring)
     + ", kørsler " + (.database.state.runs|tostring) + ", versioner " + (.database.state.versions|tostring) else empty end),
  (if .verification then "Verifikation: " + (if .verification.ok then "bestået" else "ikke bestået" end)
     + ", " + (.verification.integrity_equal|tostring) + " af " + (.verification.integrity_checks|tostring)
     + " datasammenligninger ens, mails dannet: " + (.verification.notifications|tostring) else empty end),
  (.verification.problems // [] | .[:30][] | "- " + .)' "$report" >> "$summary"
jq '{mode,exit_code,ready_for_apply,not_ready,refused,error,provenance,checkpoint,database,import,verification}' "$report"
exit "$code"
