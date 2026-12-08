# VS Code Interview Sandbox

A local Docker sandbox for coding interviews on macOS. Clone an unfamiliar Git repository in VS Code and get an npm dependency scan before you install packages.

在 Mac 上做全栈或 Web3 面试题时，可以先打开一个配好工具的 VS Code 窗口，再把对方的仓库 clone 到容器里。每家公司有独立的工作卷；所有项目共用同一套开发镜像，无需给面试仓库添加 `devcontainer.json`。

## 快速开始

**1. 在 Mac 终端准备环境。** 在终端运行以下命令，安装工具并打开第一个沙盒：

```sh
git clone https://github.com/3956ray/vscode-interview-sandbox.git
cd vscode-interview-sandbox
./setup.sh
./interview.sh "示例公司"
```

安装脚本会复用可用的本地 Docker 引擎。尚未安装运行时时可选 OrbStack 或 Docker Desktop；脚本也会准备 VS Code、远程扩展、工具链和本地漏洞库。首次构建需要联网，建议预留 25–35 GB 磁盘空间，在面试前完成。

**2. 在新打开的 VS Code 集成终端里 clone。** 工作目录是容器内的 `/work`。以下命令用公开仓库演示，实际使用时换成面试题的 Git 地址：

```sh
cd /work
git clone https://github.com/octocat/Hello-World.git
interview status
```

扫描在后台进行。完成后 VS Code 会弹出通知，点击状态栏盾牌可看完整报告；随时可再次运行 `interview status`。上面的示例适合验证 clone 流程，本身没有 npm 依赖。

**3. 下次继续。** 在 Mac 上再次运行 `./interview.sh "示例公司"` 会恢复原环境。换用新的公司名会创建独立环境。也可以直接传入仓库地址，例如 `./interview.sh "示例公司" https://github.com/octocat/Hello-World.git`。支持 HTTPS 和 SSH Git 地址，包括 Bitbucket、GitLab 和自建服务。

## 安全检测怎么做？

开发容器可以照常工作。扫描器以只读方式查看工作卷，在 clone、切换分支或修改受检文件后自动检查，全程无需运行项目脚本或安装依赖。

| 检查对象 | 检查方法 | 报告示例 |
| --- | --- | --- |
| 仓库自身 | 静态规则检查 npm 生命周期脚本、VS Code 自动任务、Dev Container 初始化命令，以及下载后直接执行等模式。 | `package.json:4` 定义了 `postinstall`，提示复核。 |
| 锁定依赖 | OSV-Scanner 读取 npm、pnpm、Yarn 锁文件，用本地 npm 公告库匹配精确版本，分别标出已知恶意包和已知漏洞。 | 锁文件路径、包名、版本、公告编号。 |
| 部分 npm 包的实际内容 | 对 npm v2/v3 锁文件中标有安装脚本或命中公告的公共包，从 npm 官方 registry 下载并核对 SHA-512。GuardDog 在独立的断网容器中静态分析压缩包，该容器无法读取项目卷。 | 包名、版本、命中的规则，或未能检查的原因。 |

**怎么读结果？** 「发现风险」时先看具体文件或包；「检查不完整」会列出缺锁文件、私有来源、库过期或超时等缺口；「未发现已知风险」仅表示已检查范围内没有命中。扫描只提醒，安装和运行始终由你决定。重新运行 `./setup.sh` 可刷新公告库。[OSV-Scanner](https://github.com/google/osv-scanner) · [GuardDog](https://github.com/DataDog/guarddog)

**隔离边界。** 开发进程以普通用户运行，宿主主目录、个人 SSH agent 和 Docker socket 均不挂载。开发容器可以访问互联网和部分宿主网络服务，项目也能读取你放入同一容器的凭据。私有仓库请使用仓库级凭据，dApp 使用测试钱包。依赖公告扫描目前覆盖 npm 生态，Maven、NuGet、Cargo 和 Go Modules 均在此范围之外。

## 支持的平台和工具版本

已在 **Apple Silicon、macOS 15.8.3、OrbStack 2.2.5、VS Code 1.149** 上验证。开发环境为 Ubuntu 24.04 `linux/amd64`，Apple Silicon 使用 x86 兼容模式。启动器也支持 Docker Desktop 本地 context，该路径已做模拟测试，尚无 Docker Desktop 实机验收记录。

以下是 2026-12-08 在开发容器中核对的版本。系统包和部分镜像标签会随重建更新。

| 开发方向 | 已验证版本 | 在沙盒里使用 |
| --- | --- | --- |
| JavaScript / TypeScript | Node.js 22.23.3、npm 10.9.9、TypeScript 5.9.3 | `node index.js`；项目定义了开发脚本时用 `npm run dev` |
| Python / Go / Rust | Python 3.12.3、Go 1.25.14、Rust 1.91.1 | `python3 main.py`、`go run .`、`cargo run` |
| Java / C++ / C# | OpenJDK 21.0.13.1、G++ 13.3、.NET SDK 10.0.404 | `mvn test`、`g++ main.cpp -o app && ./app`、`dotnet run` |
| Ethereum / EVM | Solidity 0.8.39、Foundry 1.10.1 | `forge test`；`anvil` 启动本地测试链 |
| Solana | Solana CLI 3.1.10、Anchor 1.1.2 | `anchor build` 生成链上程序和 IDL |
| Move | Sui CLI 1.85.2、Aptos CLI 9.6.0 | `sui move build`、`aptos move compile` |

VS Code 已配好 JS/TS、Python、Go（含 gopls）、Rust、Java、C/C++、C#、Solidity 和 Move 语法支持。用 **Preferences: Open Remote Settings (JSON)** 调整当前沙盒的编辑器配置。工具版本和扫描规则可在仓库内核对。[开发镜像](Dockerfile) · [扫描规则](scanner/audit.py) · [端到端测试](tests/clone-smoke.sh)
