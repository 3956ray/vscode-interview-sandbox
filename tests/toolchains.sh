#!/usr/bin/env bash
# Run inside a disposable development container as dev.
set -euo pipefail
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
cd "$dir"
for tool in node npm pnpm yarn tsc python3 uv cargo rustc solc forge anvil solana anchor sui aptos; do
    "$tool" --version | head -3
done
go version
printf 'const message: string = "ok"; console.log(message);\n' > hello.ts
tsc hello.ts --skipLibCheck && node hello.js
python3 -c 'assert sum([1,2]) == 3'
printf 'package main\nfunc main() {}\n' >hello.go
go build hello.go
printf 'fn main() {}\n' > hello.rs
rustc hello.rs -o rust-hello
mkdir -p evm/src
printf 'pragma solidity >=0.8.0; contract Example { function value() public pure returns (uint) {return 1;} }\n' >evm/src/Example.sol
(cd evm && forge build --use /usr/local/bin/solc --offline)
mkdir -p sbf/src
cat >sbf/Cargo.toml <<'TOML'
[package]
name = "sandbox-check"
version = "0.1.0"
edition = "2021"
[lib]
crate-type = ["cdylib"]
TOML
printf '#[no_mangle] pub extern "C" fn entrypoint(_: *mut u8) -> u64 { 0 }\n' >sbf/src/lib.rs
(cd sbf && cargo-build-sbf --tools-version v1.52)
anchor init --no-install --no-git --test-template mocha --template single anchor_example > /dev/null
(cd anchor_example && anchor build --no-idl)
mkdir -p aptos-project/sources
cat >aptos-project/Move.toml <<'TOML'
[package]
name = "Interview"
version = "0.0.1"
[addresses]
interview = "0x42"
TOML
printf 'module interview::example { public fun value(): u64 { 1 } }\n' > aptos-project/sources/example.move
aptos move compile --package-dir aptos-project
sui move --yes new sui_example >/dev/null
(cd sui_example && sui move build)
echo "PASS · full-stack, EVM, Anchor/SBF, Aptos Move and Sui Move builds"
