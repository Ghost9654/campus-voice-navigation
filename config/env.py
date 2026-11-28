"""
Reads settings from a plain text file, so you don't have to retype `set NAME=value`
in every terminal window. Put lines like  NAME=value  in a file called local.env
next to manage.py (copy local.env.example to start). Real environment variables win
over the file. Never share local.env: it can contain private paths and keys.
"""
import os
from pathlib import Path


def load_env(path):
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))
