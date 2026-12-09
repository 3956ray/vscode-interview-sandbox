# shellcheck shell=bash
available_tools=(typescript python java cpp csharp go rust solidity foundry anchor sui aptos)

profile_usage() {
    cat <<'HELP'
./setup.sh                         轻量版：Git、Node.js/npm、VS Code 和安全扫描
./setup.sh --with java,go,anchor   轻量版加所选工具（逗号或空格分隔）
./setup.sh --all                   安装全部工具和语言扩展
可选：typescript python java cpp csharp go rust solidity foundry anchor sui aptos
anchor 包含 Solana、Rust 和 Yarn；foundry 包含 Solidity 编译器。
HELP
}

select_profile() {
    tools=()
    profile=light
    local requested=" " token tool
    case "${1:-}" in
        '') [ "$#" = 0 ] || return 1 ;;
        --all) [ "$#" = 1 ] || return 1; requested=" ${available_tools[*]} " ;;
        --with)
            shift
            [ "$#" -gt 0 ] || return 1
            for token in "$@"; do
                [[ "$token" =~ ^[a-z]+(,[a-z]+)*$ ]] || return 1
                requested+="${token//,/ } "
            done
            for token in $requested; do
                [[ " ${available_tools[*]} " == *" $token "* ]] || { echo "未知工具：$token" >&2; return 1; }
            done ;;
        *) return 1 ;;
    esac
    [[ "$requested" != *' anchor '* ]] || requested+='rust '
    [[ "$requested" != *' foundry '* ]] || requested+='solidity '
    for tool in "${available_tools[@]}"; do
        if [[ "$requested" == *" $tool "* ]]; then tools+=("$tool"); fi
    done
    if [ "${#tools[@]}" = "${#available_tools[@]}" ]; then profile=all
    elif [ "${#tools[@]}" -gt 0 ]; then
        local IFS=-
        profile="${tools[*]}"
    fi
}

build_profile() {
    local tool
    local build_args
    if [ "$profile" = light ]; then
        build light "$1" --build-arg "CODE_COMMIT=$2"
    else
        build_args=(--build-arg "CODE_COMMIT=$2" --build-arg "TOOLS=${tools[*]}")
        for tool in "${tools[@]}"; do
            case "$tool" in
                java) build_args+=(--build-arg JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64) ;;
                csharp) build_args+=(--build-arg DOTNET_FILES=dotnet-files --build-arg DOTNET_ROOT=/usr/share/dotnet) ;;
                rust) build_args+=(--build-arg RUST_FILES=rust-files) ;;
                go) build_args+=(--build-arg GO_FILES=go-files) ;;
            esac
        done
        if [ "$profile" = all ]; then build_args+=(--build-arg VERIFY_ALL=1); fi
        build ready "$1" "${build_args[@]}"
    fi
}
