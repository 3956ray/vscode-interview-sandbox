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


def orphan_empty_lock(data):
    try:
        lock = json.loads(data)
        return (isinstance(lock, dict) and lock.get("lockfileVersion") in (2, 3)
                and lock.get("packages") == {} and not lock.get("dependencies"))
    except (ValueError, UnicodeDecodeError):
        return False


def snapshot(root, read=False, ignored=None):
    signature = hashlib.sha256()
    files, gaps, repos = {}, [], []
    roots = set()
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
            roots.add(rel)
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
                            data = f.read(meta.st_size)
                            if (name in {"package-lock.json", "npm-shrinkwrap.json"}
                                    and "package.json" not in names and rel not in roots
                                    and not roots.intersection(rel.parents) and orphan_empty_lock(data)):
                                if ignored is not None:
                                    ignored.append(path)
                            else:
                                files[path] = data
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


def render(report, phase=""):
    advisories = report.get("advisories", {})
    severity = report.get("severity", {})
    malware = {pkg for (mal, _), packages in advisories.items() if mal for pkg in packages}
    vulns = sum(not mal for mal, _ in advisories)
    issues = sorted(set(report["findings"]), key=lambda x: (not x.startswith("高风险"), x))
    gaps = sorted(set(report["gaps"]))
    review = report.get("review_rules", {})
    positive = bool(advisories or issues or review)
    if phase:
        title = phase
    else:
        title = "发现风险" if positive else "检查不完整" if gaps else "未发现已知风险"
        if positive and gaps:
            title += " · 检查不完整"
        checked = report.get("osv_checked")
        result = f"{len(malware)} 个包版本" if malware else "未命中（已查范围）" if checked else "未评估"
        title += f" · 已知恶意包：{result} · 漏洞公告：{vulns}"
    lines = [title, "仓库：" + (", ".join(map(safe, report["repos"])) or "等待 git clone"),
             f"扫描版本：{report['revision'][:12]} · {time.strftime('%Y-%m-%d %H:%M:%S %Z')}"]
    priorities = ["CRITICAL", "HIGH", "MODERATE", "MEDIUM", "LOW"]
    def ranking(key):
        levels = severity.get(key, ())
        return next((i for i, level in enumerate(priorities) if level in levels), len(priorities))
    ordered = sorted(advisories, key=lambda k: (not k[0], ranking(k), k[1]))
    def advisory_line(key):
        mal, identifier = key
        rank = ranking(key)
        level = priorities[rank] if rank < len(priorities) else "未标级"
        return f"{'已知恶意包' if mal else '已知漏洞'} · {safe(identifier)} · {level} · " + ", ".join(map(safe, sorted(advisories[key])))
    high = [x for x in issues if x.startswith("高风险")]
    if positive:
        lines += ["", "先看这些（最多三项）"]
        top = [advisory_line(k) for k in ordered if k[0]] + list(map(safe, high))
        by_package = {}
        for key in ordered:
            if not key[0]:
                for pkg in advisories[key]:
                    by_package.setdefault(pkg, []).append(key)
        def priority(pkg):
            keys = by_package[pkg]
            return ranking(keys[0]), -len(keys), pkg
        for pkg in sorted(by_package, key=priority):
            keys = by_package[pkg]
            rank = ranking(keys[0])
            level = priorities[rank] if rank < len(priorities) else "未标级"
            top.append(f"已知漏洞 · {safe(pkg)} · {len(keys)} 条公告 · 最高级别 {level}")
        top.extend("复核 · " + safe(pkg) + " · GuardDog 行为规则" for pkg in sorted(review))
        top.extend(safe(x) for x in issues if x not in high)
        lines.extend(top[:3])
    if ordered:
        lines += ["", "公告详情（同一公告合并，保留版本和锁文件）"]
        for key in ordered:
            lines.append(advisory_line(key))
            for pkg, paths in sorted(advisories[key].items()):
                lines.append("  " + safe(pkg) + " → " + ", ".join(map(safe, sorted(paths))))
    if issues:
        lines += ["", "仓库脚本复核", *map(safe, issues)]
    for section, label in [("review_rules", "包行为需复核（静态规则命中）"),
                           ("capabilities", "能力提示（仅说明代码具有相应能力）")]:
        groups = report.get(section, {})
        if groups:
            lines += ["", label]
            for pkg, rules in sorted(groups.items()):
                paths = set().union(*rules.values())
                lines.append(safe(pkg) + " · " + ", ".join(map(safe, sorted(rules))) +
                             " · " + ", ".join(map(safe, sorted(paths))))
    lines += ["", f"覆盖：OSV 已检查 {len(report.get('osv_checked', ()))} 个锁文件"]
    if "database_age_days" in report:
        lines.append(f"OSV 库龄：{report['database_age_days']} 天")
    lines.extend("未覆盖 · " + safe(x) for x in gaps)
    lines.extend("范围外 · " + safe(x) + " · 仓库外的空锁文件" for x in report.get("ignored", []))
    lines.extend("已检查包内容 · " + safe(x) for x in sorted(set(report["checked_packages"])))
    return "\n".join(lines) + "\n"


def write(report, phase):
    data = render(report, phase)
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
                ignored = []
                revision, files, gaps, repos = snapshot(WORK, read=True, ignored=ignored)
                report = dict(revision=revision, repos=repos, findings=[], gaps=gaps, checked_packages=[], ignored=ignored)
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
