"""Run with PYTHONPATH=src and a writable work directory as argv[1]."""

import json
import os
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import psutil

from lantern.service import Store, analyze

base = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ["LANTERN_HOME"] = str(base / "db")
root = base / "project"
root.mkdir()
(root / "project.godot").write_text(
    '[application]\nconfig/name="Scale"\nrun/main_scene="res://00/0.tres"\n'
)
for i in range(10000):
    path = root / f"{i // 100:02}/{i}.tres"
    if i % 100 == 0:
        path.parent.mkdir()
    target = (i + 1) % 10000
    path.write_text(
        f'[gd_resource type="Resource" format=3]\n[ext_resource type="Resource" path="res://{target // 100:02}/{target}.tres" id="1"]\n[resource]\nresource_name="{i}"\n',
        encoding="utf-8",
    )
store = Store()
proc = psutil.Process()
print(
    platform.platform(),
    platform.python_version(),
    platform.processor(),
    psutil.virtual_memory().total,
)
for mode in ["cold", "incremental"]:
    start = perf_counter()
    snapshot = store.scan(root, [], lambda *_: None, lambda: False)
    elapsed = perf_counter() - start
    data = analyze(snapshot, [])
    mem = proc.memory_info()
    assert data["stats"]["count"] == 10001
    assert sum(f["cycle"] for f in data["files"].values()) == 10000
    print(
        json.dumps(
            {
                "mode": mode,
                "seconds": elapsed,
                "total_seconds": perf_counter() - start,
                "peak_mib": mem.peak_wset / 1048576,
                "rss_mib": mem.rss / 1048576,
                "bytes": data["stats"]["size"],
                "reused": snapshot["reused"],
            }
        )
    )
