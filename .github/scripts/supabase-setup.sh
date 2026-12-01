#!/usr/bin/env bash
# The steps of supabase-setup.yml. CI runs this same script in the same order against disposable
# databases, so the workflow logic is tested, not a copy of it.
#
#   supabase-setup.sh push   <dry-run|apply> [extra arguments for scripts.supabase_install]
#   supabase-setup.sh verify <dry-run|apply> [extra arguments]
#
# Environment: SUPABASE_ADMIN_DB_URL, REPORT_DIR, and for push SUPABASE_CLI_BIN and CONFIRM.
# Exit codes of scripts.supabase_install: 0 passed, 2 incomplete, 3 refused, 4 database error,
# 5 unexpected error. Before installation (dry-run) only 0 and 2 are acceptable for verify.
set -euo pipefail
step="${1:-}"
mode="${2:-}"
shift 2 || true
case "$mode" in
  dry-run|apply) ;;
  *) echo '::error::Tilstanden skal være dry-run eller apply.'; exit 64 ;;
esac
out="${REPORT_DIR:?REPORT_DIR mangler}"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
mkdir -p "$out"

read_report() {
  # A missing or unreadable report is itself a failure. Nothing is silently skipped.
  local file="$1"
  if [[ ! -s "$file" ]] || ! jq -e 'type=="object"' "$file" > /dev/null 2>&1; then
    echo "::error::Rapporten $(basename "$file") blev ikke skrevet. Se trinnets log."
    echo "Rapporten $(basename "$file") mangler." >> "$summary"
    return 1
  fi
}

case "$step" in
  push)
    report="$out/push.json"
    rm -f "$report"
    set +e
    python -m scripts.supabase_install push --mode "$mode" --confirm "${CONFIRM:-}" \
      --cli "${SUPABASE_CLI_BIN:?SUPABASE_CLI_BIN mangler}" --report "$report" "$@" > "$out/push.log"
    code=$?
    set -e
    # The tool redacts its own output, including the CLI's. Show it for the log.
    cat "$out/push.log"
    read_report "$report" || exit 1
    jq -r '"Dry-run/installation: " + (if .exit_code==0 then "gennemført" elif .refused then "afvist: " + .refused elif .error then "fejl: " + .error else "ikke bestået" end)
           + (if .pending then ". Ventende migrationer: " + (.pending|length|tostring) else "" end)' "$report" >> "$summary"
    exit "$code"
    ;;
  verify)
    report="$out/verify.json"
    rm -f "$report"
    set +e
    python -m scripts.supabase_install verify --report "$report" "$@" > /dev/null
    code=$?
    set -e
    read_report "$report" || exit 1
    jq -r --arg mode "$mode" '"Tilstand: " + $mode + ". Verifikation: "
      + (if .ok then "bestået" elif .refused then "afvist: " + .refused elif .error then "fejl: " + .error
         elif (.installed|not) then "ikke installeret endnu" else "ikke bestået" end)' "$report" >> "$summary"
    jq -r '(.missing_migrations // [] | if length>0 then "Mangler migrationer: " + join(", ") else empty end),
           (if (.problem_count // 0) > 30 then "Viser 30 af " + (.problem_count|tostring) + " afvigelser. Alle står i rapporten." else empty end),
           (.problems // [] | .[:30][] | "- " + .)' "$report" >> "$summary"
    jq '{ok,installed,schema_present,applied,missing_migrations,objects,rls_enabled_beyond_expected,problem_count,refused,error,exit_code}' "$report"
    if [[ "$mode" == "apply" ]]; then
      exit "$code"  # After installation everything must pass.
    fi
    if [[ "$code" -ne 0 && "$code" -ne 2 ]]; then
      exit "$code"  # Refusals and errors are real failures, also in a dry-run.
    fi
    exit 0
    ;;
  *)
    echo '::error::Ukendt trin.'
    exit 64
    ;;
esac
