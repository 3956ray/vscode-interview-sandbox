#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib/mac.sh"
[ "$#" -ge 1 ] && [ "$#" -le 2 ] && [ -n "$1" ] || fail "用法：./interview.sh 公司名 [Git地址]"
company=$1
url=${2:-}
case "$url" in ''|https://*|git@*:*|ssh://*) ;; *) fail "请提供 HTTPS 或 SSH Git 地址。" ;; esac
select_engine || fail "本地运行时未就绪，请先运行 ./setup.sh"
locate_code || fail "请先运行 ./setup.sh 安装 VS Code。"
if ! docker image inspect "$DEV" >/dev/null 2>&1; then DEV=local/interview-dev:v1; fi
for image in "$DEV" "$SCAN"; do docker image inspect "$image" >/dev/null 2>&1 || fail "请先运行 ./setup.sh"; done
id=$(printf '%s' "$company" | shasum -a 256 | cut -c1-20)
name="interview-$id"
# Keep each image's writable home while sharing the company's project and reports.
dev_image=$(docker image inspect --format '{{.Id}}' "$DEV")
dev_name=$name
if [ "$DEV" != local/interview-dev:v1 ]; then
    # A rebuild can give identical layers a fresh provenance/index digest.
    digest=$(docker image inspect -f '{{json .RootFS.Layers}} {{json .Config}}' "$dev_image" | shasum -a 256 | cut -c1-12)
    dev_name="$name-dev-$digest"
fi
common=(--platform linux/amd64 --cap-drop ALL --security-opt no-new-privileges --pids-limit 1024 --label "interview.company.id=$id")
ensure_container() {
    local instance=$1
    shift
    if ! docker container inspect "$instance" >/dev/null 2>&1; then
        docker create --name "$instance" "${common[@]}" "$@" >/dev/null || docker container inspect "$instance" >/dev/null
    fi
    [ "$(docker inspect -f '{{index .Config.Labels "interview.company.id"}}' "$instance")" = "$id" ] || fail "容器名称已被占用：$instance"
    docker start "$instance" >/dev/null
}
# Seed the empty work volume from the development image (/work belongs to dev).
# The report volume must similarly be initialized by the scanner image first.
docker run --rm --platform linux/amd64 --network none --cap-drop ALL -v "$name-reports:/reports" "$SCAN" true
ensure_container "$dev_name" --init --mount "type=volume,src=$name-work,dst=/work" \
    --mount "type=volume,src=$name-reports,dst=/reports,readonly" "$dev_image"
ensure_container "$name-packages" --init --restart unless-stopped --network none --read-only --memory 1g --cpus 1 \
    --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777 -e HOME=/tmp -e GUARDDOG_MAX_UNCOMPRESSED_SIZE=100000000 \
    -e GUARDDOG_MAX_FILE_COUNT=5000 -v "$name-inbox:/inbox:ro" -v "$name-answers:/answers" "$SCAN" python3 /opt/scanner/worker.py
# Scanner state lives on named volumes. Refresh only our disposable reporter.
old_scan=$(docker container inspect -f '{{.Id}}' "$name-scan" 2>/dev/null || true)
if [ -n "$old_scan" ]; then
    owner=$(docker inspect -f '{{index .Config.Labels "interview.company.id"}}' "$old_scan")
    old_format=$(docker inspect -f '{{index .Config.Labels "interview.report.format"}}' "$old_scan")
    new_format=$(docker image inspect -f '{{index .Config.Labels "interview.report.format"}}' "$SCAN")
    if [ "$owner" = "$id" ] && [ "$old_format" != "$new_format" ]; then
        docker rm -f "$old_scan" >/dev/null || ! docker container inspect "$old_scan" >/dev/null 2>&1
    fi
fi
ensure_container "$name-scan" --init --restart unless-stopped --read-only --memory 2g --cpus 2 \
    --tmpfs /tmp:rw,nosuid,nodev,size=384m,mode=1777 -e HOME=/tmp -e OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=/db \
    -e GUARDDOG_MAX_UNCOMPRESSED_SIZE=100000000 -e GUARDDOG_MAX_FILE_COUNT=5000 \
    -v "$name-inbox:/inbox" -v "$name-answers:/answers" -v "$name-work:/work:ro" -v "$name-reports:/reports" -v interview-osv-v1:/db:ro "$SCAN"
if [ -n "$url" ]; then
    # Only pass the remote as one argument. Never run repository config on the Mac.
    ttyargs=(-i); if [ -t 0 ] && [ -t 1 ]; then ttyargs+=(-t); fi
    repo=${url%/}
    repo=${repo##*/}
    repo=${repo##*:}
    repo=${repo%.git}
    [[ "$repo" =~ ^[[:alnum:]_.-]+$ && "$repo" != "." && "$repo" != ".." ]] || fail "请在沙盒终端手动 clone 此地址。"
    if docker exec "$dev_name" test -d "/work/$repo"; then
        existing=$(docker exec "$dev_name" git -C "/work/$repo" config --local --get remote.origin.url) || fail "目标目录已存在。"
        [ "$existing" = "$url" ] || fail "目标目录已有其他仓库。"
    else
        docker exec "${ttyargs[@]}" -w /work "$dev_name" git clone -- "$url" "$repo" ||
            echo "clone 未成功，仍将打开工作区。可在里面配置仓库凭据后重试。" >&2
    fi
fi
echo "已打开公司环境 · $company · $DOCKER_CONTEXT · 容器可联网，宿主网络服务可能可达。"
prepare_editor
authority=$(printf '{"containerName":"/%s"}' "$dev_name" | xxd -p | tr -d '\n')
editor_cli --new-window --folder-uri "vscode-remote://attached-container+$authority/work"
