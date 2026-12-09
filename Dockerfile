FROM mcr.microsoft.com/dotnet/sdk:10.0-noble@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff AS dotnet
FROM ubuntu:24.04 AS common
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 unzip bzip2 git && rm -rf /var/lib/apt/lists/*
COPY lib/releases.json lib/install-tools /opt/interview/

FROM common AS scan
LABEL interview.report.format="2"
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/scan && /opt/scan/bin/pip install --no-cache-dir guarddog==3.2.0
RUN bash /opt/interview/install-tools osv
ENV PATH="/opt/scan/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY scanner /opt/scanner
RUN install -d -o nobody -g nogroup /reports /inbox /answers
USER nobody
CMD ["python3","/opt/scanner/watch.py"]

FROM node:22-bookworm-slim AS nodejs
FROM golang:1.25-bookworm AS golang
FROM golang AS go_editor
RUN GOTOOLCHAIN=local GOBIN=/out go install golang.org/x/tools/gopls@v0.21.1

FROM rust:1.91-slim-bookworm AS rustlang
FROM common AS development
RUN apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config libssl-dev libudev-dev libclang-dev libusb-1.0-0 libz3-4 libpq5 libsqlite3-0 python3-venv openssh-client ripgrep xz-utils jq file && rm -rf /var/lib/apt/lists/*
COPY --from=nodejs /usr/local/bin/node /usr/local/bin/node
COPY --from=nodejs /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx && npm install -g pnpm@10 yarn@1 typescript@5
COPY --from=golang /usr/local/go /usr/local/go
COPY --from=rustlang /usr/local/cargo/bin /usr/local/cargo/bin
COPY --from=rustlang /usr/local/rustup /usr/local/rustup
ENV RUSTUP_HOME=/usr/local/rustup PATH="/opt/solana-release/bin:/usr/local/go/bin:/usr/local/cargo/bin:${PATH}"
RUN bash /opt/interview/install-tools solc foundry uv
RUN bash /opt/interview/install-tools solana anchor sbf
RUN bash /opt/interview/install-tools aptos sui
RUN usermod -l dev -d /home/dev -m ubuntu && groupmod -n dev ubuntu && install -d -o dev -g dev /work /home/dev/.cache/solana/v1.52 && ln -s /opt/platform-tools /home/dev/.cache/solana/v1.52/platform-tools
COPY lib/interview /usr/local/bin/interview
USER dev
WORKDIR /work
CMD ["sleep","infinity"]

# Prepare editor tools once for all company containers, using this Mac's VS Code build.
FROM development AS ready
ARG CODE_COMMIT
RUN test -n "$CODE_COMMIT" && mkdir -p /home/dev/.vscode-server/bin/$CODE_COMMIT && curl -fLsS --retry 3 "https://update.code.visualstudio.com/commit:$CODE_COMMIT/server-linux-x64/stable" | tar xz --strip-components=1 -C /home/dev/.vscode-server/bin/$CODE_COMMIT
RUN /home/dev/.vscode-server/bin/$CODE_COMMIT/bin/code-server --extensions-dir /home/dev/.vscode-server/extensions --install-extension ms-python.python --install-extension golang.go --install-extension rust-lang.rust-analyzer --install-extension JuanBlanco.solidity --install-extension damirka.move-syntax
COPY editor /opt/interview/editor
COPY lib/package-extension.py /opt/interview/
RUN python3 /opt/interview/package-extension.py /opt/interview/editor /tmp/interview.vsix && /home/dev/.vscode-server/bin/$CODE_COMMIT/bin/code-server --extensions-dir /home/dev/.vscode-server/extensions --install-extension /tmp/interview.vsix && rm /tmp/interview.vsix
USER root
RUN chown dev:dev /home/dev/.cache /home/dev/.cache/solana /usr/local/rustup /usr/local/rustup/toolchains /usr/local/rustup/settings.toml && usermod -G '' dev && install -d -o dev -g dev /opt/solana-release/bin/platform-tools-sdk/sbf/dependencies
USER dev
COPY tests/toolchains.sh /opt/interview/verify-tools
# Warm language caches; keep generated test accounts and source trees out of the layer.
RUN mkdir -p /home/dev/.svm/0.8.39 && ln -s /usr/local/bin/solc /home/dev/.svm/0.8.39/solc-0.8.39 && bash /opt/interview/verify-tools && rm -rf /home/dev/.sui/sui_config

# JVM, native and .NET projects use the same isolated development user.
USER root
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-21-jdk-headless maven cmake ninja-build gdb libicu74 liblttng-ust1t64 && rm -rf /var/lib/apt/lists/*
COPY --from=dotnet /usr/share/dotnet /usr/share/dotnet
ENV JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 DOTNET_ROOT=/usr/share/dotnet DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
RUN ln -s /usr/share/dotnet/dotnet /usr/local/bin/dotnet
USER dev
RUN /home/dev/.vscode-server/bin/$CODE_COMMIT/bin/code-server --extensions-dir /home/dev/.vscode-server/extensions --install-extension redhat.java --install-extension vscjava.vscode-java-debug --install-extension ms-vscode.cpptools --install-extension ms-vscode.cmake-tools --install-extension ms-dotnettools.csharp
COPY tests/managed-native.sh /opt/interview/verify-managed-native
RUN DOTNET_GENERATE_ASPNET_CERTIFICATE=false bash /opt/interview/verify-managed-native
COPY --from=go_editor /out/gopls /usr/local/bin/gopls
