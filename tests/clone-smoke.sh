#!/usr/bin/env bash
# Uses unique, disposable Docker names. No host directory is mounted.
set -euo pipefail
# shellcheck source=lib/mac.sh
source "$(dirname "$0")/../lib/mac.sh"
select_engine || fail "Docker unavailable"
id="interview-test-$(uuidgen | tr '[:upper:]' '[:lower:]')"
run=(docker run --platform linux/amd64 --cap-drop ALL --security-opt no-new-privileges)
cleanup() {
    docker rm -f "$id-scan" "$id-worker" >/dev/null 2>&1 || true
    for volume in work reports inbox answers; do docker volume rm "$id-$volume" >/dev/null 2>&1 || true; done
}
trap cleanup EXIT
# Seed /work with the real development user's ownership before the read-only scanner attaches.
"${run[@]}" --rm --network none -v "$id-work:/work" "$DEV" test -w /work
"${run[@]}" -d --name "$id-worker" --read-only --network none --tmpfs /tmp:mode=1777 -e HOME=/tmp \
    -v "$id-inbox:/inbox:ro" -v "$id-answers:/answers" "$SCAN" python3 /opt/scanner/worker.py >/dev/null
"${run[@]}" -d --name "$id-scan" --read-only --tmpfs /tmp:mode=1777 -e HOME=/tmp \
    -v "$id-work:/work:ro" -v "$id-reports:/reports" -v "$id-inbox:/inbox" -v "$id-answers:/answers" \
    -v interview-osv-v1:/db:ro -e OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=/db "$SCAN" >/dev/null
"${run[@]}" --rm -i --network none -v "$id-work:/work" "$DEV" sh -se <<'GUEST'
mkdir /tmp/source
cd /tmp/source
git init -q
echo '{"scripts":{"postinstall":"touch SHOULD_NOT_RUN"},"dependencies":{"lodash":"4.17.11","is-number":"7.0.0"}}' >package.json
cat > package-lock.json <<'LOCK'
{"name":"fixture","lockfileVersion":3,"packages":{"":{"dependencies":{"lodash":"4.17.11","is-number":"7.0.0"}},"node_modules/lodash":{"version":"4.17.11"},"node_modules/is-number":{"version":"7.0.0","hasInstallScript":true,"resolved":"https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz","integrity":"sha512-41Cifkg6e8TylSpdtTpeLVMqvSBEVzTttHvERD741+pnZ8ANv0004MRL43QKPDlK9cGvNp6NZWZUBlbGXYxxng=="}}}
LOCK
git add .
git -c user.name=Test -c user.email=test@example.invalid commit -qm demo
git clone -q /tmp/source /work/demo
GUEST
wait_report() {
    local expression=$1 text
    for ((i=0; i<90; i++)); do
        text=$(docker exec "$id-scan" cat /reports/status.txt 2>/dev/null || true)
        if [[ "$text" == *"$expression"* ]]; then echo "$text"; return; fi
        sleep 2
    done
    echo "$text" >&2
    return 1
}
result=$(wait_report '已检查包内容 · demo/package-lock.json · is-number@7.0.0')
[[ "$result" == *'lodash@4.17.11 → demo/package-lock.json'* ]]
[[ "$result" == *'生命周期 postinstall'* ]]
docker exec "$id-scan" test ! -e /work/demo/SHOULD_NOT_RUN
"${run[@]}" --rm -i --network none -v "$id-work:/work" "$DEV" sh -se <<'GUEST'
cd /work/demo
git switch -qc docs
rm package.json package-lock.json
echo "// harmless" >index.js
GUEST
wait_report '未发现已知风险'
"${run[@]}" --rm --network none -v "$id-reports:/reports:ro" "$DEV" interview status | grep '未发现已知风险'
echo "PASS · ordinary clone, OSV, offline archive analysis, no hook execution, branch rescan"
