# Empty payload stages keep unselected SDKs out of the build graph.
ARG GO_FILES=no-tools
ARG RUST_FILES=no-tools
ARG DOTNET_FILES=no-tools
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


FROM common AS notification
COPY editor /opt/interview/editor
COPY lib/package-extension.py /opt/interview/
RUN python3 /opt/interview/package-extension.py /opt/interview/editor /tmp/interview.vsix

FROM node:22-bookworm-slim AS nodejs
FROM golang:1.25-bookworm AS go_editor
RUN GOTOOLCHAIN=local GOBIN=/out go install golang.org/x/tools/gopls@v0.21.1
FROM scratch AS go-files
COPY --from=go_editor /usr/local/go /usr/local/go
COPY --from=go_editor /out/gopls /usr/local/bin/gopls

FROM rust:1.91-slim-bookworm AS rustlang
FROM scratch AS rust-files
COPY --from=rustlang /usr/local/cargo/bin /usr/local/cargo/bin
COPY --from=rustlang /usr/local/rustup /usr/local/rustup

FROM scratch AS dotnet-files
COPY --from=dotnet /usr/share/dotnet /usr/share/dotnet
FROM scratch AS no-tools
FROM ${GO_FILES} AS selected-go
FROM ${RUST_FILES} AS selected-rust
FROM ${DOTNET_FILES} AS selected-dotnet

FROM ubuntu:24.04 AS light
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY --from=nodejs /usr/local/bin/node /usr/local/bin/node
COPY --from=nodejs /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN usermod -l dev -d /home/dev -m ubuntu && groupmod -n dev ubuntu && usermod -G '' dev && install -d -o dev -g dev /work
COPY lib/interview /usr/local/bin/interview
USER dev
WORKDIR /work
CMD ["sleep","infinity"]
ARG CODE_COMMIT
ENV VSCODE_AGENT_FOLDER=/home/dev/.vscode-server
RUN test -n "$CODE_COMMIT" && mkdir -p "$VSCODE_AGENT_FOLDER/bin/$CODE_COMMIT" && curl -fLsS --retry 3 "https://update.code.visualstudio.com/commit:$CODE_COMMIT/server-linux-x64/stable" -o /tmp/server.tgz && tar xzf /tmp/server.tgz --strip-components=1 -C "$VSCODE_AGENT_FOLDER/bin/$CODE_COMMIT" && rm /tmp/server.tgz
RUN --mount=from=notification,source=/tmp/interview.vsix,target=/tmp/interview.vsix "$VSCODE_AGENT_FOLDER/bin/$CODE_COMMIT/bin/code-server" --extensions-dir "$VSCODE_AGENT_FOLDER/extensions" --install-extension /tmp/interview.vsix

FROM light AS ready
USER root
COPY --from=selected-go / /
COPY --from=selected-rust / /
COPY --from=selected-dotnet / /
ENV RUSTUP_HOME=/usr/local/rustup PATH="/opt/solana-release/bin:/usr/local/go/bin:/usr/local/cargo/bin:${PATH}" DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
ARG TOOLS
ARG VERIFY_ALL=0
ARG JAVA_HOME
ARG DOTNET_ROOT
ENV JAVA_HOME=$JAVA_HOME DOTNET_ROOT=$DOTNET_ROOT
COPY lib/releases.json lib/install-tools lib/install-selected /opt/interview/
RUN bash /opt/interview/install-selected system $TOOLS
USER dev
RUN bash /opt/interview/install-selected editor $TOOLS
RUN --mount=type=bind,source=tests,target=/opt/tests if [ "$VERIFY_ALL" = 1 ]; then bash /opt/tests/toolchains.sh && DOTNET_GENERATE_ASPNET_CERTIFICATE=false bash /opt/tests/managed-native.sh && rm -rf /home/dev/.sui/sui_config; fi
