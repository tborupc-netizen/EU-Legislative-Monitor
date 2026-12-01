#!/usr/bin/env bash
# Start a disposable local Supabase stack for CI. The pinned CLI pulls images from public.ecr.aws.
# Its anonymous data quota is shared by GitHub's runner IP addresses and can be exhausted
# ("toomanyrequests: Data limit exceeded"). Then retry with the original images on Docker Hub.
# The CLI reads its settings with the prefix SUPABASE_, so the registry override is
# SUPABASE_INTERNAL_IMAGE_REGISTRY. If it had no effect, the retry is still a plain second attempt.
set -euo pipefail
cli="$1"
log="$2"
services=storage-api,imgproxy,realtime,studio,mailpit,postgres-meta,edge-runtime,logflare,vector,supavisor
if "$cli" start -x "$services" > "$log" 2>&1; then
  exit 0
fi
if ! grep -q 'toomanyrequests' "$log"; then
  cat "$log"
  exit 1
fi
echo '::warning::Supabase-images kunne ikke hentes fra public.ecr.aws (kvote). Prøver Docker Hub.'
"$cli" stop --no-backup >> "$log" 2>&1 || true
sleep 20
if SUPABASE_INTERNAL_IMAGE_REGISTRY=docker.io "$cli" start -x "$services" >> "$log" 2>&1; then
  exit 0
fi
grep -E 'Retrying after|toomanyrequests' "$log" | tail -10
exit 1
