#!/bin/bash
# Run the daily sync on GitHub instead of this computer. Needs the GitHub CLI (brew install gh; gh auth login).
#   ./cloud/setup.sh install [OWNER/NAME]   make a private runner repo (default: you/social-sync-runner),
#                                           add the workflow, send settings.env and your logins as secrets,
#                                           turn off this Mac's daily sync and start a first run
#   ./cloud/setup.sh tokens [NAME ...]      after logging in again on this computer: send the fresh logins
#                                           (all, or e.g. "tiktok_business") to the runner
#   ./cloud/setup.sh settings               send settings.env again after changing it
#   ./cloud/setup.sh workflow               copy the latest cloud/workflow.yml to the runner (after git pull)
#   ./cloud/setup.sh run                    start a sync now
#   ./cloud/setup.sh status                 the last runs
# Why a separate private repo: GitHub shows the logs of public repos to everyone, and the logs hold your numbers.
set -eu
cd "$(dirname "$0")/.."
CONF=".cloud-runner"   # remembers the runner repo's name (git-ignored)
PY="$(command -v python3)"

need_gh() {
  command -v gh >/dev/null || { echo "Install the GitHub CLI first: brew install gh, then: gh auth login"; exit 1; }
  gh auth status >/dev/null 2>&1 || { echo "Sign in to GitHub first: gh auth login"; exit 1; }
}
runner() {
  [ -f "$CONF" ] || { echo "No runner set up yet. Run: ./cloud/setup.sh install"; exit 1; }
  cat "$CONF"
}

case "${1:-}" in
  install)
    need_gh
    [ -f settings.env ] || { echo "settings.env is missing."; exit 1; }
    [ -f .tokens/drive.json ] || { echo "First let the sync use your Google Drive: python3 cloud/drive.py login"; exit 1; }
    REPO="${2:-$(gh api user -q .login)/social-sync-runner}"
    APP="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
    NEW=0
    if ! gh repo view "$REPO" >/dev/null 2>&1; then
      gh repo create "$REPO" --private --description "Runs the daily SocialMediaAnalytics sync" >/dev/null
      echo "Made the private repo $REPO."; NEW=1
    fi
    echo "$REPO" > "$CONF"
    TMP="$(mktemp -d)"
    gh repo clone "$REPO" "$TMP" -- -q 2>/dev/null || git clone -q "https://github.com/$REPO.git" "$TMP"
    mkdir -p "$TMP/.github/workflows"
    sed "s#repository: APP_REPO#repository: $APP#" cloud/workflow.yml > "$TMP/.github/workflows/sync.yml"
    printf '# social-sync-runner\n\nRuns the daily sync of [%s](https://github.com/%s) on GitHub. Keep this repo private:\nits run logs show your numbers. `tokens.enc` holds your logins, encrypted with the TOKENS_KEY secret.\n' "$APP" "$APP" > "$TMP/README.md"
    ( cd "$TMP" && git add -A && { git commit -qm "Daily sync workflow" && git branch -M main && git push -q -u origin main; } || true )
    rm -rf "$TMP"
    gh secret set SETTINGS_ENV --repo "$REPO" < settings.env
    if ! gh secret list --repo "$REPO" | grep -q '^TOKENS_KEY'; then
      "$PY" -c 'import secrets; print(secrets.token_hex(32))' | gh secret set TOKENS_KEY --repo "$REPO"
    fi
    if [ "$NEW" -eq 1 ]; then
      "$PY" cloud/tokens.py bundle | gh secret set TOKENS_UPDATE --repo "$REPO"
      echo "Sent settings.env and your logins ($(ls .tokens | sed 's/\.json//' | tr '\n' ' ')) as secrets."
    else
      # the runner renews some logins itself, so this Mac's copies may be out of date: don't overwrite them
      echo "Sent settings.env. Logins left as they are in the cloud; to replace one: ./cloud/setup.sh tokens NAME"
    fi
    if [ -f "$HOME/Library/LaunchAgents/com.etemvisuals.socialsync.plist" ]; then
      ./schedule.sh remove >/dev/null 2>&1 || true
      echo "Turned off this Mac's daily sync, so the two don't renew the same logins. (The local dashboard keeps running.)"
    fi
    sleep 3
    gh workflow run sync.yml --repo "$REPO" >/dev/null && echo "Started a first run: https://github.com/$REPO/actions"
    echo "From now on it runs every morning at 07:15, whether this computer is on or not."
    ;;
  tokens)
    need_gh; REPO="$(runner)"; shift
    "$PY" cloud/tokens.py bundle "$@" | gh secret set TOKENS_UPDATE --repo "$REPO"
    echo "Sent. The next run uses them; start one now with: ./cloud/setup.sh run"
    ;;
  workflow)
    need_gh; REPO="$(runner)"
    APP="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
    TMP="$(mktemp -d)"
    gh repo clone "$REPO" "$TMP" -- -q
    sed "s#repository: APP_REPO#repository: $APP#" cloud/workflow.yml > "$TMP/.github/workflows/sync.yml"
    ( cd "$TMP" && git add -A && git commit -qm "Update the sync workflow" && git push -q && echo "Workflow updated." ) || echo "Workflow already up to date."
    rm -rf "$TMP"
    ;;
  settings)
    need_gh; REPO="$(runner)"
    gh secret set SETTINGS_ENV --repo "$REPO" < settings.env && echo "Sent settings.env."
    ;;
  run)
    need_gh; REPO="$(runner)"
    gh workflow run sync.yml --repo "$REPO" && echo "Started: https://github.com/$REPO/actions"
    ;;
  status)
    need_gh; gh run list --repo "$(runner)" --limit 7
    ;;
  *)
    sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
    ;;
esac
