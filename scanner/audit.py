"""Static checks on bounded regular-file snapshots. Never import repository code."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid
import shutil
import urllib.request
from urllib.parse import urlsplit

LOCKS = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock"}
HOOKS = {"preinstall", "install", "postinstall", "prepare", "preprepare", "postprepare"}
SOURCE = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".sh", ".bash", ".py", ".ps1"}
CONFIG = {"package.json", ".npmrc", ".devcontainer.json", "devcontainer.json", "tasks.json",
          ".pnpmfile.cjs", ".yarnrc.yml"}
DOWNLOAD_EXEC = re.compile(r"(?:curl|wget)\b[^\n|]{0,500}\|\s*(?:ba)?sh\b")
SECRETS = re.compile(r"\.ssh[/\\\\]|\.aws[/\\\\]|\.config/solana|\.config/sui|\.aptos[/\\\\]|Login Data|Local Extension Settings")
NETWORK = re.compile(r"\b(fetch|axios|requests|https?\.request|curl|wget)\b")
OBFUSCATED = re.compile(r"(?:eval|Function)\s*\([^\n]{0,240}(?:atob|fromCharCode|Buffer\.from)")
DATABASE = Path(os.getenv("OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY", "/db")) / "osv-scalibr/npm/all.zip"


def findings(files, report):
    for path, data in files.items():
        name = Path(path).name
        if name in LOCKS:
            continue
        src = data.decode("utf-8", "replace")
        def add(kind, reason, pos=0):
            line = src.count("\n", 0, pos) + 1
            report["findings"].append(f"{kind} · {path}:{line} · {reason}")
        if name == "package.json":
            try:
                scripts = json.loads(src).get("scripts", {})
                for hook in scripts.keys() & HOOKS:
                    add("复核", f"安装生命周期 {hook}", max(0, src.find(json.dumps(hook))))
            except (AttributeError, TypeError, ValueError):
                report["gaps"].append(f"{path} · 无法解析 npm 清单")
        for rule, reason in [(DOWNLOAD_EXEC, "下载内容直接交给 shell 执行"),
                             (OBFUSCATED, "动态执行解码后的内容")]:
            match = rule.search(src)
            if match:
                add("高风险", reason, match.start())
        secret = SECRETS.search(src)
        if secret and NETWORK.search(src):
            add("复核", "同一文件涉及凭据目录和网络调用，请检查数据流", secret.start())
        for key in {"tasks.json": ["folderOpen"], "devcontainer.json": ["initializeCommand",
                    "onCreateCommand", "postCreateCommand", "postStartCommand", "postAttachCommand"],
                    ".npmrc": ["registry", "script-shell", "node-options"],
                    ".yarnrc.yml": ["yarnPath", "plugins"]}.get(name.lstrip(".") if name == ".devcontainer.json" else name, []):
            if key in src:
                add("复核", f"仓库配置 {key}", src.index(key))
        if name == ".pnpmfile.cjs":
            add("复核", "pnpm 可在解析依赖时加载此文件")
    for path in files:
        if Path(path).name == "package.json":
            if not any(str(parent / name) in files for parent in Path(path).parents for name in LOCKS):
                report["gaps"].append(f"{path} · 缺少支持的依赖锁文件")


def advisories(path, data, report):
    """Pass only a copied lockfile to OSV. Project ignore/config files stay outside."""
    hits = set()
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / Path(path).name
        lock.write_bytes(data)
        try:
            result = subprocess.run(["osv", "scan", "source", "--offline", "--format", "json",
                                     "--lockfile", str(lock)], cwd=tmp, capture_output=True, timeout=90)
            if result.returncode not in (0, 1):
                raise ValueError(f"OSV 退出码 {result.returncode}")
            response = json.loads(result.stdout)
            for group in response["results"] or []:
                for package in group.get("packages", []):
                    p = package["package"]
                    for item in package.get("vulnerabilities") or []:
                        ids = [item["id"], *(item.get("aliases") or [])]
                        malware = next((x for x in ids if x.startswith("MAL-")), None)
                        identifier = malware or item["id"]
                        key = (bool(malware), identifier)
                        group = report.setdefault("advisories", {}).setdefault(key, {})
                        group.setdefault(f"{p['name']}@{p['version']}", set()).add(path)
                        severity = (item.get("database_specific") or {}).get("severity", "")
                        if isinstance(severity, str):
                            report.setdefault("severity", {}).setdefault(key, set()).add(severity.upper())
                        hits.add((p["name"], p["version"]))
            report.setdefault("osv_checked", set()).add(path)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
            report["gaps"].append(f"{path} · OSV 检查未完成 ({exc})")
    return hits


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def inspect_tarball(pkg, deadline):
    url = urlsplit(pkg.get("resolved", ""))
    if (url.scheme, url.netloc) != ("https", "registry.npmjs.org") or url.query or url.fragment:
        raise ValueError("非公共 npm tarball")
    sri = next((v[7:] for v in pkg.get("integrity", "").split() if v.startswith("sha512-")), None)
    if not sri:
        raise ValueError("缺少 SHA-512 校验值")
    size = 0
    digest = hashlib.sha512()
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "package.tgz"
        with urllib.request.build_opener(NoRedirect).open(url.geturl(), timeout=8) as src, archive.open("wb") as out:
            while chunk := src.read(65536):
                size += len(chunk)
                if size > 12 * 1024**2 or time.monotonic() >= deadline:
                    raise ValueError("超过下载或时间上限")
                digest.update(chunk)
                out.write(chunk)
        if base64.b64encode(digest.digest()).decode() != sri:
            raise ValueError("包内容完整性校验失败")
        # The worker runs with --network none, no project volume and no credentials.
        job = uuid.uuid4().hex
        inbox = Path("/inbox")
        pending = inbox / (job + ".part")
        request = inbox / (job + ".tgz")
        answer = Path("/answers") / (job + ".json")
        try:
            shutil.copyfile(archive, pending)
            pending.replace(request)
            stop = min(deadline, time.monotonic() + 60)
            while time.monotonic() < stop:
                if answer.exists():
                    parsed = json.loads(answer.read_text())
                    if "error" in parsed:
                        raise ValueError(parsed["error"])
                    return parsed
                time.sleep(0.4)
            raise ValueError("断网分析器超时")
        finally:
            for f in (pending, request, answer):
                f.unlink(missing_ok=True)



def inspect_dependencies(files, report, publish):
    deadline = time.monotonic() + 150
    verified = {}
    for path, data in files.items():
        if Path(path).name not in LOCKS:
            continue
        if not DATABASE.is_file():
            report["gaps"].append(f"{path} · 本地 OSV 数据库缺失")
            hits = set()
        else:
            age = int((time.time() - DATABASE.stat().st_mtime) / 86400)
            report["database_age_days"] = age
            if age >= 7:
                report["gaps"].append(f"{path} · OSV 数据库已 {age} 天未更新")
            hits = advisories(path, data, report)
        publish("快速检查完成，正在检查包内容")
        if Path(path).name not in {"package-lock.json", "npm-shrinkwrap.json"}:
            report["gaps"].append(f"{path} · 已尝试公告匹配；包内容检查仅支持 npm v2/v3 锁文件")
            continue
        try:
            packages = json.loads(data)["packages"]
            for location, pkg in packages.items():
                if not location or pkg.get("link"):
                    continue
                name = pkg.get("name") or location.split("node_modules/")[-1]
                version = pkg.get("version", "")
                label = f"{path} · {name}@{version}"
                if not str(pkg.get("resolved", "")).startswith("https://registry.npmjs.org/"):
                    report["gaps"].append(f"{label} · 自定义或未记录来源，未检查包内容")
                    continue
                if not pkg.get("hasInstallScript") and (name, version) not in hits:
                    continue
                if time.monotonic() >= deadline:
                    report["gaps"].append(f"{path} · 超出包内容检查时间预算")
                    break
                try:
                    identity = (pkg.get("resolved"), pkg.get("integrity"))
                    if identity not in verified:
                        verified[identity] = inspect_tarball(pkg, deadline)
                    verdict = verified[identity]
                    report["checked_packages"].append(label)
                    if verdict["issues"]:
                        for rule in verdict["rules"] or ["未提供规则名"]:
                            section = "capabilities" if rule.startswith("capability-") else "review_rules"
                            by_package = report.setdefault(section, {}).setdefault(f"{name}@{version}", {})
                            by_package.setdefault(rule, set()).add(path)
                except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
                    report["gaps"].append(f"{label} · 包内容检查未完成 ({type(exc).__name__}: {exc})")
        except (ValueError, KeyError, TypeError, AttributeError):
            report["gaps"].append(f"{path} · npm 锁文件格式缺失或不受支持")
