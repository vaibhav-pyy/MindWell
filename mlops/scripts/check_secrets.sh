#!/usr/bin/env bash
# Fails if anything that looks like a real credential is committed. Run from the repository root.
# Secrets are read only from environment variables (.env locally, which git ignores; CI secrets in GitHub).
set -u
PATTERNS='AIza[0-9A-Za-z_-]{35}|sk-[A-Za-z0-9]{32,}|AC[0-9a-f]{32}|SK[0-9a-f]{32}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(PASSWORD|SECRET_KEY|API_KEY|AUTH_TOKEN)=[^[:space:]$"'"'"'{}<>]{8,}'
hits=$(git grep -nIE "$PATTERNS" -- . ':!*.example' ':!mlops/scripts/check_secrets.sh' ':!*.lock' || true)
if [ -n "$hits" ]; then
  echo "Possible secrets committed:"; echo "$hits"; exit 1
fi
if git ls-files --error-unmatch .env >/dev/null 2>&1; then echo ".env is tracked by git"; exit 1; fi
echo "No hardcoded secrets found in $(git ls-files | wc -l) tracked files; .env is not tracked."
