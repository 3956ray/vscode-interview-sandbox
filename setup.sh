#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib/mac.sh"
source "$ROOT/lib/profiles.sh"
if [ "$#" = 1 ] && [ "$1" = --help ]; then profile_usage; exit 0; fi
select_profile "$@" || { profile_usage >&2; exit 2; }
[ "$(uname -s)" = Darwin ] || fail "首版安装器支持 macOS。"
install_app() {
    if command -v brew >/dev/null; then
        brew install --cask "$1"
    else
        local directory
        directory=$(mktemp -d)
        curl -fLsS --retry 2 "$2" -o "$directory/app"
        if [ "$1" = visual-studio-code ]; then
            ditto -xk "$directory/app" "$directory"
            cp -R "$directory/Visual Studio Code.app" /Applications/
        else
            mkdir "$directory/mount"
            hdiutil attach -nobrowse -readonly -mountpoint "$directory/mount" "$directory/app"
            local copied=0
            ditto "$directory/mount/$3.app" "/Applications/$3.app" || copied=$?
            hdiutil detach "$directory/mount"
            [ "$copied" = 0 ] || fail "无法复制 $3.app；请检查 /Applications 写入权限"
        fi
        rm -rf "$directory"
    fi
}
if ! select_engine; then
    arch=$(uname -m)
    if [ -d /Applications/OrbStack.app ]; then app=OrbStack
    elif [ -d /Applications/Docker.app ]; then app=Docker
    else
        printf '安装哪个运行时？[1] OrbStack（默认） [2] Docker Desktop：'
        read -r choice
        case "$choice" in
            ''|1) app=OrbStack; [ "$arch" != x86_64 ] || arch=amd64
                  install_app orbstack "https://cdn-updates.orbstack.dev/$arch/OrbStack_v2.2.5_21124_$arch.dmg" OrbStack ;;
            2) app=Docker; [ "$arch" != x86_64 ] || arch=amd64
               install_app docker-desktop "https://desktop.docker.com/mac/main/$arch/Docker.dmg" Docker ;;
            *) fail "请选择 1 或 2。" ;;
        esac
    fi
    open -a "$app"
    export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin:/Applications/OrbStack.app/Contents/MacOS/xbin"
    echo "等待 $app 就绪；首次启动时请完成运行时自己的欢迎界面。"
    for ((i=0; i<90; i++)); do select_engine && break; sleep 2; done
    select_engine || fail "$app 未就绪。完成启动后重新运行 setup.sh。"
fi
locate_code || { install_app visual-studio-code https://update.code.visualstudio.com/latest/darwin-universal/stable 'Visual Studio Code'; locate_code; }
echo "本地 Docker context：$DOCKER_CONTEXT。本次安装：$profile。构建缓存可复用。"
df -h "$HOME" | tail -1
prepare_editor
editor_cli --install-extension ms-vscode-remote.remote-containers
commit=$("$CODE" --version | awk '/^[0-9a-f]+$/ && length($0)==40 {print; exit}')
[ -n "$commit" ] || fail "无法识别 VS Code server 版本。"
build scan "$SCAN"
docker run --rm --platform linux/amd64 --user 0 -v interview-osv-v1:/db "$SCAN" python3 /opt/scanner/update_db.py
profile_image="local/interview-dev:$profile"
build_profile "$profile_image" "$commit"
# Verify the runtime before switching profiles. Running it also unpacks lazy image layers.
docker run --rm --platform linux/amd64 --network none "$profile_image" sh -ec 'git --version && node --version && npm --version && test -w /work && command -v interview'
docker tag "$profile_image" "$DEV"
echo "准备耗时 ${SECONDS}s（含下载与缓存）。当前引擎报告的镜像大小："
docker image ls --format '{{.Repository}}:{{.Tag}} {{.Size}}' --filter "reference=$profile_image" --filter "reference=$SCAN"
echo "准备完成。运行 ./interview.sh 公司名 [Git地址]。查看可选工具：./setup.sh --help"
