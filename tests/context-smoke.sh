#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib/mac.sh
source "$(dirname "$0")/../lib/mac.sh"
docker() {
    case "$*" in
        "context show") echo remote-office ;;
        "context inspect remote-office "*) echo ssh://remote-office ;;
        "context inspect orbstack "*) echo unix:///test/orbstack.sock ;;
        "context inspect desktop-linux "*) echo unix:///test/desktop.sock ;;
        "--context $working info "*) return 0 ;;
        "--context remote-office info "*) echo "Unexpected remote call" >&2; exit 3 ;;
        *) return 1 ;;
    esac
}
unset INTERVIEW_CONTEXT
for working in orbstack desktop-linux; do
    export DOCKER_HOST=ssh://remote-office
    select_engine
    [ "$DOCKER_CONTEXT" = "$working" ] && [ -z "${DOCKER_HOST:-}" ]
done
echo "PASS · local context selection, unavailable runtime fallback"
