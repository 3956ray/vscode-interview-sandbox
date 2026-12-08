"""Poll the company volume, debounce checkouts and publish atomic advisory reports."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from audit import CONFIG, LOCKS, SOURCE, DATABASE, findings, inspect_dependencies

WORK = Path("/work")
REPORTS = Path("/reports")
SKIP = {"node_modules", ".vscode-server", "__pycache__"}
MAX_FILE = 8 << 20
MAX_TOTAL = 64 << 20


def commit_at(gfd):
    """Read only regular files below .git, without following untrusted refs or links."""
    def read(parts, limit):
        fd = os.dup(gfd)
        try:
            for part in parts[:-1]:
                child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(leaf, "rb") as f:
                return f.read(limit).decode("ascii", "replace") if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else ""
        finally:
            os.close(fd)
    try:
        head = read(["HEAD"], 512).strip()
        if head.startswith("ref: refs/"):
            ref = head[5:]
            parts = ref.split("/")
            if not all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) and p not in {".", ".."} for p in parts):
                return ""
            try:
                head = read(parts, 128).strip()
            except FileNotFoundError:
                head = next((line.split()[0] for line in read(["packed-refs"], 1 << 20).splitlines()
                             if line.endswith(" " + ref)), "")
        return head if re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", head) else ""
    except OSError:
        return ""


def snapshot(root, read=False):
    signature = hashlib.sha256()
    files, gaps, repos = {}, [], []
    total = entries = 0
    def error(exc):
        gaps.append(f"无法读取 {getattr(exc, 'filename', '')}")
    for directory, dirs, names, dfd in os.fwalk(root, onerror=error):
        rel = Path(directory).relative_to(root)
        entries += len(names) + len(dirs)
        if entries > 60000:
            gaps.append("文件数量超过 60000，部分目录未扫描")
            break
        if ".git" in dirs or ".git" in names:
            repos.append(str(rel))
        dirs[:] = sorted(d for d in dirs if d not in SKIP and d != ".git")
        for name in sorted(names):
            path = str(rel / name)
            if name not in CONFIG | LOCKS and Path(name).suffix not in SOURCE:
                continue
            try:
                meta = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                signature.update(repr((path, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_mode)).encode())
                if not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_FILE or total + meta.st_size > MAX_TOTAL:
                    gaps.append(f"{path} · 跳过特殊文件或超过大小限制")
                    continue
                total += meta.st_size
                if read:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
                    with os.fdopen(fd, "rb") as f:
                        if stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                            files[path] = f.read(meta.st_size)
                        else:
                            gaps.append(f"{path} · 扫描时文件已替换")
            except OSError as exc:
                error(exc)
        # Watch Git metadata as plain files, without invoking git on the checkout.
        if str(rel) in repos:
            try:
                gfd = os.open(".git", os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
                try:
                    commit = commit_at(gfd)
                    if commit:
                        repos[-1] += "@" + commit[:12]
                        signature.update(commit.encode())
                    for key in ("HEAD", "index", "packed-refs", "FETCH_HEAD"):
                        try:
                            s = os.stat(key, dir_fd=gfd, follow_symlinks=False)
                            signature.update(str((key, s.st_mtime_ns, s.st_size)).encode())
                        except FileNotFoundError:
                            pass
                finally:
                    os.close(gfd)
            except OSError:
                gaps.append(f"{rel} · 外部 Git 元数据未跟踪")
    stamp = DATABASE.stat().st_mtime_ns if DATABASE.exists() else 0
    signature.update(repr((repos, gaps, stamp)).encode())
    return signature.hexdigest(), files, gaps, repos


def safe(text):
    return "".join(c if c.isprintable() else "?" for c in str(text))[:600]


def write(report, phase):
    issues = list(dict.fromkeys(map(safe, report["findings"])))
    gaps = list(dict.fromkeys(map(safe, report["gaps"])))
    title = phase or ("发现风险" if issues else "检查不完整" if gaps else "未发现已知风险")
    if issues and gaps and not phase:
        title += " · 检查不完整"
    lines = [title, f"仓库：{', '.join(map(safe, report['repos'])) or '等待 git clone'}",
             f"扫描版本：{report['revision'][:12]} · {time.strftime('%Y-%m-%d %H:%M:%S %Z')}"]
    if "database_age_days" in report:
        lines.append(f"OSV 库龄：{report['database_age_days']} 天")
    lines.extend(issues + ["未覆盖 · " + x for x in gaps])
    lines.extend("已检查包内容 · " + safe(x) for x in report["checked_packages"])
    lines.append("npm 可使用 npm ci --ignore-scripts。手动运行项目命令仍会执行仓库代码。")
    lines.append("范围：仓库脚本静态规则、npm 生态锁文件公告、选中公共 npm 包的内容。")
    data = "\n".join(lines) + "\n"
    tmp = REPORTS / "status.tmp"
    tmp.write_text(data)
    tmp.replace(REPORTS / "status.txt")


def main():
    seen = pending = None
    while True:
        try:
            revision, _, gaps, repos = snapshot(WORK)
            if revision != seen and revision != pending:
                pending = revision
                write(dict(revision=revision, repos=repos, findings=[], gaps=gaps, checked_packages=[]),
                      "等待检出稳定，准备扫描" if repos else "等待 git clone")
            elif revision != seen and (repos or gaps):
                revision, files, gaps, repos = snapshot(WORK, read=True)
                report = dict(revision=revision, repos=repos, findings=[], gaps=gaps, checked_packages=[])
                def publish(phase):
                    write(report, phase)
                findings(files, report)
                publish("仓库静态检查完成，正在检查依赖")
                inspect_dependencies(files, report, publish)
                if snapshot(WORK)[0] == revision:
                    publish("")
                    seen = revision
                else:
                    pending = None
            elif not repos:
                seen = revision
        except Exception as exc:
            write(dict(revision="unknown", repos=[], findings=[], gaps=[str(exc)], checked_packages=[]),
                  "检查不完整 · 扫描器将重试")
        time.sleep(3)


if __name__ == "__main__":
    main()
