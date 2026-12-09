#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib/profiles.sh
source "$(dirname "$0")/../lib/profiles.sh"
build() { printf '%s\n' "$@"; }

select_profile
[[ $profile == light ]]
[[ $(build_profile example commit | head -1) == light ]]

select_profile --with rust,anchor go,foundry go
[[ $profile == go-rust-solidity-foundry-anchor ]]
args=$(build_profile example commit)
[[ $args == *GO_FILES=go-files* && $args == *RUST_FILES=rust-files* ]]
[[ $args != *DOTNET_FILES=* && $args != *VERIFY_ALL=* ]]

select_profile --with csharp
args=$(build_profile example commit)
[[ $args == *DOTNET_FILES=dotnet-files* && $args != *RUST_FILES=* ]]

select_profile --all
[[ $profile == all && ${#tools[@]} -eq ${#available_tools[@]} ]]
args=$(build_profile example commit)
[[ $args == *VERIFY_ALL=1* ]]

for invalid in '--with' '--with java,bad' '--with java,,go' '--all go' '--unknown'; do
    read -r -a args <<<"$invalid"
    if select_profile "${args[@]}" 2>/dev/null; then exit 1; fi
done
echo "PASS · light, optional SDKs, dependency resolution, all, invalid options"
