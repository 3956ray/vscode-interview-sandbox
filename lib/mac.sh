# shellcheck shell=bash
# Shared macOS entry points. Resolve the engine once and scope every Docker call.
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
STATE="${XDG_STATE_HOME:-$HOME/Library/Application Support}/interview-sandbox"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.docker/bin:$HOME/.orbstack/bin:/Applications/Docker.app/Contents/Resources/bin:/Applications/OrbStack.app/Contents/MacOS/xbin:$PATH"
DEV=local/interview-dev:current
SCAN=local/interview-scan:v1

fail() { echo "$*" >&2; exit 1; }

select_engine() {
    unset DOCKER_HOST
    local ctx endpoint
    for ctx in "${INTERVIEW_CONTEXT:-$(docker context show 2>/dev/null || true)}" orbstack desktop-linux default; do
        [ -n "$ctx" ] || continue
        endpoint=$(docker context inspect "$ctx" --format '{{.Endpoints.docker.Host}}' 2>/dev/null) || continue
        case "$endpoint" in unix://*) ;; *) continue ;; esac
        if docker --context "$ctx" info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
            export DOCKER_CONTEXT="$ctx"
            return 0
        fi
    done
    return 1
}

locate_code() {
    CODE="/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
    [ -x "$CODE" ] || CODE=$(command -v code) || return 1
}

editor_cli() {
    # A separate local VS Code process, extension directory and GnuPG home.
    # An inert socket path also prevents a GUI login shell from restoring the agent.
    env -u VSCODE_IPC_HOOK_CLI SSH_AUTH_SOCK="$STATE/no-agent" GNUPGHOME="$STATE/gnupg" DISPLAY= \
        GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0 \
        "$CODE" --user-data-dir "$STATE/editor-$DOCKER_CONTEXT" --extensions-dir "$STATE/extensions" "$@"
}

prepare_editor() {
    local userdir="$STATE/editor-$DOCKER_CONTEXT/User"
    mkdir -p "$userdir" "$STATE/extensions" "$STATE/gnupg"
    chmod 700 "$STATE/gnupg"
    cat > "$userdir/settings.json" <<'JSON'
{
  "dev.containers.copyGitConfig": false,
  "dev.containers.gitCredentialHelperConfigLocation": "none",
  "dev.containers.dockerCredentialHelper": false,
  "dev.containers.githubCLILoginWithToken": false,
  "remote.autoForwardPorts": false,
  "remote.localPortHost": "localhost",
  "task.allowAutomaticTasks": "off",
  "extensions.ignoreRecommendations": true,
  "security.workspace.trust.enabled": true,
  "chat.agentHost.devContainer.credentialForwarding.enabled": false
}
JSON
}

build() {
    docker build --platform linux/amd64 --target "$1" -t "$2" "${@:3}" "$ROOT"
}
