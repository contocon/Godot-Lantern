"""Check the Beacon engine log against independently specified observations."""
import argparse
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--extra", action="store_true")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    spec = json.loads((here / "expected.json").read_text(encoding="utf-8"))
    log = args.log.read_text(encoding="utf-8-sig")
    paths = re.findall(r"Completed load for: 'res://(.+?)' remapped ", log)
    expected = set(spec["default_completed"])
    if args.extra:
        expected.update(spec["extra_only"])
    if set(paths) != expected:
        raise SystemExit(f"Missing {expected - set(paths)}, unexpected {set(paths) - expected}")
    if paths.count(spec["dynamic_texture"]) != spec["double_load_count"]:
        raise SystemExit("Unexpected number of texture observations")
    if "Failed loading resource" in log or "SCRIPT ERROR" in log:
        raise SystemExit("Godot reported a resource or script error")
    for marker in (
        "PROBE double=true cached=true",
        "PROBE uid=res://identity.tres",
        "PROBE hidden=hidden",
        "PROBE passed=true",
    ):
        if marker not in log:
            raise SystemExit(f"Missing {marker}")
    for a, b in spec["duplicates"]:
        if (here / "beacon" / a).read_bytes() != (here / "beacon" / b).read_bytes():
            raise SystemExit("Duplicate test resources differ")
    print(f"Beacon verified ({len(expected)} source observations)")


if __name__ == "__main__":
    main()
