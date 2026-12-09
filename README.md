# VS Code Interview Sandbox

在 Mac 上打开一个专门做面试题的 VS Code 环境。仓库、依赖和编译产物都放在本地 Docker 容器里，每家公司有独立的工作目录。把对方的仓库 clone 进去，安装依赖前就能看到安全扫描结果。

## 开始使用

**在 Mac 终端安装并打开沙盒。** 默认安装 Git、Node.js（含 npm）、VS Code 扫描提示和安全扫描器。首次构建需要联网。安装器会复用本机的 OrbStack 或 Docker Desktop。

```sh
git clone https://github.com/3956ray/vscode-interview-sandbox.git
cd vscode-interview-sandbox
./setup.sh
./interview.sh "公司名"
```

**在新打开的 VS Code 终端里做题。** 进入 `/work`，把下面的地址换成面试仓库的 Git 地址：

```sh
cd /work
git clone "面试仓库地址"
```

扫描会自动开始。点 VS Code 状态栏的盾牌，或在终端运行 `interview status` 查看报告。下次在 Mac 的安装目录运行 `./interview.sh "公司名"` 就能继续；换个名字会打开另一个沙盒。

**轻量版实测约 2.04 GB**（Mac / OrbStack，首次启动后）：开发镜像 1.35 GB、扫描镜像 581 MB、离线 npm 漏洞库 224 MB，两个镜像共享约 116 MB 的 Ubuntu 基础层。构建缓存、Mac 上的应用和项目依赖另计。选择全量版时，首次构建仍建议预留 25–35 GB。

## 选择工具

在 Mac 的沙盒安装目录运行其中一条，然后用 `./interview.sh "公司名"` 打开。

```sh
./setup.sh                        # 轻量版
./setup.sh --with java,csharp,go  # 轻量版 + Java、C#、Go
./setup.sh --with anchor,foundry  # 轻量版 + Solana/Anchor、Rust、Foundry、Solidity
./setup.sh --all                  # 一键全装
```

可选名称：`typescript`（含 pnpm、Yarn）、`python`、`java`、`cpp`、`csharp`、`go`、`rust`、`solidity`、`foundry`、`anchor`、`sui`、`aptos`。Anchor 自动带上 Solana CLI、SBF、Rust 和 Yarn；Foundry 带上 Solidity 编译器。

每次 `--with` 指定这次需要的完整组合。用 `interview.sh` 重新打开同一家公司，新窗口会使用该组合，并沿用 `/work` 里的项目和扫描报告。容器家目录按镜像独立保存。多个公司共用工具镜像。

## 安全扫描看什么

| 检查项            | 检查内容                                                                                                                          |
| :---------------- | :-------------------------------------------------------------------------------------------------------------------------------- |
| 仓库脚本          | 静态检查安装钩子、VS Code 自动任务和容器初始化命令。例如，发现 `postinstall` 时，报告会指出文件和行号，方便你在安装前读一遍脚本。 |
| 已知风险依赖      | OSV-Scanner 读取 npm、pnpm 或 Yarn 锁文件，用本地公告库核对包名和版本，标出已知漏洞或恶意包。                                     |
| 可疑 npm 包的内容 | 对 npm v2/v3 锁文件中标有安装脚本或命中公告的公共包，扫描器校验下载包的 SHA-512，再交给断网容器里的 GuardDog 做静态分析。         |

先看首行的已知恶意包匹配结果，再看「先看这些」的优先项。相同漏洞公告合并显示，并列出所有命中的版本与锁文件。GuardDog 的行为规则另列复核；联网、读文件等能力单独列出，只有能力提示时不会触发风险警告。真实的检查缺口仍会标出，仓库外没有对应清单的空 npm 锁文件单列为范围外。扫描只提醒，运行命令由你决定。

开发容器可以联网，也能读取你放进去的凭据。宿主主目录、个人 SSH agent 和 Docker socket 均不挂载。做 Web3 题目时请使用测试钱包。

## 开发环境

工具和对应的 VS Code 扩展按安装选项配置，项目无需自带 `devcontainer.json`。**依赖漏洞扫描目前覆盖 npm 生态。**

<details>
<summary>查看实测版本和平台兼容性</summary>

| 环境                    | 已验证版本（2026-12-08）                         |
| :---------------------- | :----------------------------------------------- |
| JavaScript / TypeScript | Node.js 22.23.3 · npm 10.9.9 · TypeScript 5.9.3  |
| Python / Go / Rust      | Python 3.12.3 · Go 1.25.14 · Rust 1.91.1         |
| Java / C++ / C#         | OpenJDK 21.0.13.1 · G++ 13.3 · .NET SDK 10.0.404 |
| EVM                     | Solidity 0.8.39 · Foundry 1.10.1                 |
| Solana                  | Solana CLI 3.1.10 · Anchor 1.1.2                 |
| Move                    | Sui CLI 1.85.2 · Aptos CLI 9.6.0                 |

实测主机为 Apple Silicon Mac，使用 macOS 15.8.3、OrbStack 2.2.5 和 VS Code 1.149。容器运行 Ubuntu 24.04（linux/amd64）。Docker Desktop 的运行时选择逻辑已通过模拟测试，尚未做实机验证。

</details>
