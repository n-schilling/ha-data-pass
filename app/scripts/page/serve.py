"""Starts the app's web page with made-up data, inside the built image.

Run by scripts/screenshots.py in a throwaway container (`--tmpfs /data`):

    docker run --entrypoint python3 -v "$PWD/scripts/page:/page:ro" <image> /page/serve.py

Fill in for the app (reference: Crash Guard, scripts/page/serve.py and
demo_data.py): write_demo() lays out made-up data as the app's services write
it, then the page of the image runs unchanged, as the user it runs as in the
app. Its clock stands still at NOW, so the pictures only change when the page
does. Standard library only; it runs with the python3 of the image.
"""

from __future__ import annotations

import os
import pwd
import runpy
import sys
import time
from datetime import datetime
from pathlib import Path

# The page of the image, as the service web/run starts it
PAGE = Path("/usr/local/lib/__SLUG___web.py")
DATA = Path("/data/__SLUG__")
# The page's own user, when it runs as one (it should: no root next to the
# Supervisor token); None keeps root
USER: str | None = None
NOW = datetime.fromisoformat("2026-11-10T09:12:40+01:00").timestamp()


def write_demo(data: Path) -> None:
    """Made-up data, laid out as the app writes it; nothing from a real host."""
    data.mkdir(parents=True, exist_ok=True)
    # (data / "status.json").write_text(json.dumps({...}))


def main() -> None:
    if not PAGE.exists():
        sys.exit(f"{PAGE} is not in the image: fill in scripts/page/serve.py for the app's page")
    write_demo(DATA)
    if USER:
        user = pwd.getpwnam(USER)
        # As web/run leaves it: the data readable for the page's group
        for path in [DATA, *DATA.rglob("*")]:
            os.chown(path, 0, user.pw_gid)
            os.chmod(path, 0o2750 if path.is_dir() else 0o640)
        os.environ.pop("SUPERVISOR_TOKEN", None)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    time.time = lambda: NOW
    runpy.run_path(str(PAGE), run_name="__main__")


if __name__ == "__main__":
    main()
