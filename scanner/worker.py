"""Run GuardDog on verified tarballs in a dedicated, networkless worker."""
import json
import os
from pathlib import Path
import re
import subprocess
import time


def scan(path):
    if set(os.listdir("/sys/class/net")) != {"lo"} or Path("/work").exists():
        raise ValueError("包分析器必须断网，且不可挂载工作区")
    result = subprocess.run(["guarddog", "npm", "scan", str(path), "--no-sandbox", "--output-format=json"],
                            capture_output=True, timeout=45, cwd="/tmp", check=True)
    parsed = json.loads(result.stdout)
    if parsed.get("errors"):
        raise ValueError("GuardDog 部分检测失败")
    return {"issues": int(parsed["issues"]), "rules": [k for k, v in parsed["results"].items() if v]}


def main():
    while True:
        for path in Path("/inbox").glob("*.tgz"):
            if not re.fullmatch(r"[0-9a-f]{32}", path.stem):
                continue
            answer = Path("/answers") / (path.stem + ".json")
            if answer.exists():
                continue
            try:
                payload = scan(path)
            except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                payload = {"error": str(exc)[:240]}
            tmp = answer.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload))
            tmp.replace(answer)
        time.sleep(0.4)


if __name__ == "__main__":
    main()
