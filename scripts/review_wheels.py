"""Maintainer-only review of a NEW wheel set. Never invoked by a build."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler


def review(path):
    info = path.lstat()
    match = re.fullmatch(
        r"([a-z0-9_]+)-([0-9]+(?:\.[0-9]+)*)-[a-z0-9_.]+-[a-z0-9_]+-(?:win_amd64|any)\.whl",
        path.name,
    )
    if not match or not stat.S_ISREG(info.st_mode) or getattr(
        info, "st_file_attributes", 0
    ) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Expected only regular Windows x64 / universal wheels")
    name, version = match.groups()
    name = name.replace("_", "-")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with build_opener(ProxyHandler({})).open(url, timeout=40) as response:
        if urlsplit(response.url).netloc != "pypi.org" or urlsplit(response.url).scheme != "https":
            raise ValueError("Unexpected index redirect")
        release = json.load(response)
    for wheel in release["urls"]:
        location = urlsplit(wheel["url"])
        if (wheel["filename"] == path.name and wheel["packagetype"] == "bdist_wheel"
                and not wheel["yanked"] and wheel["size"] == info.st_size
                and location.scheme == "https" and location.netloc == "files.pythonhosted.org"
                and wheel["digests"]["sha256"] == digest):
            return name, f"{name}=={version} --hash=sha256:{digest}  # {path.name}"
    raise ValueError(f"PyPI file or digest mismatch: {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    args = parser.parse_args()
    files = list(args.wheelhouse.iterdir())
    if not files:
        raise ValueError("Empty wheel directory")
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = dict(pool.map(review, files))
    if len(rows) != len(files):
        raise ValueError("Duplicate wheel project")
    print("# Windows x64, CPython 3.13. Reviewed wheels from https://pypi.org/simple/")
    for project in sorted(rows):
        print(rows[project])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Review failed ({type(error).__name__}). Check wheel files and PyPI.")
