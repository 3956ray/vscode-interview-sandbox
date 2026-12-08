"""Update the database independently of any repository. Keep the last working copy."""
import os
from pathlib import Path
import tempfile
import time
import urllib.request
import shutil
import zipfile

destination = Path("/db/osv-scalibr/npm/all.zip")
destination.parent.mkdir(parents=True, exist_ok=True)
if destination.exists() and time.time() - destination.stat().st_mtime < 86400:
    print("npm OSV database is current")
else:
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        try:
            with urllib.request.urlopen("https://osv-vulnerabilities.storage.googleapis.com/npm/all.zip", timeout=60) as response:
                shutil.copyfileobj(response, tmp)
            tmp.flush()
            with zipfile.ZipFile(tmp.name) as archive:
                if not archive.namelist() or archive.testzip():
                    raise ValueError("Invalid OSV archive")
            os.chmod(tmp.name, 0o644)
            os.replace(tmp.name, destination)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
