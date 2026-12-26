"""Release-only checks. No network, package installation or application imports."""
import hashlib
from pathlib import Path
import os
import re
import sys
import zipfile

from stage_windows import files, normal, resources


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with normal(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def nameset(paths):
    names = list(paths)
    require(len({p.casefold() for p in names}) == len(names), "Duplicate or case collision")
    for name in names:
        require(name and name == Path(name).as_posix() and not Path(name).is_absolute()
                and not any(t in name for t in ("\\", ":", "\n", "\r", "\0"))
                and ".." not in Path(name).parts, "Unexpected archive path")
    return set(names)


def manifest(path):
    rows = []
    for line in path.read_text("utf8").splitlines():
        h, name = line.split("  ", 1)
        require(re.fullmatch("[a-f0-9]{64}", h), "Invalid SHA-256")
        rows.append((name, h))
    nameset(name for name, _ in rows)
    return dict(rows)


def hashes(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in files(root)}


def exact(actual, expected, label):
    diff = sorted(k for k in set(actual) | set(expected) if actual.get(k) != expected.get(k))
    require(not diff, label + " mismatch: " + str(diff[:4]))


def verify_archive(path, expected):
    with zipfile.ZipFile(normal(path)) as z:
        names = nameset(z.namelist())
        require(names == set(expected), "ZIP manifest mismatch")
        for entry in z.infolist():
            require((entry.external_attr >> 28) in (0, 8), "Non-file ZIP entry")
            with z.open(entry) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == expected[entry.filename],
                        "ZIP content mismatch")


def archive(folder, output, expected):
    exact(hashes(folder), expected, "Tree before ZIP")
    entries = {folder.name + "/" + key: h for key, h in expected.items()}
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(expected):
            z.write(normal(folder / name), folder.name + "/" + name)
    verify_archive(output, entries)
    return entries


SECRET = re.compile(
    rb"(?i)gh[pousr]_[\w-]{25,}|github_pat_[\w-]{30,}|sk-[\w-]{32,}|AIza[\w-]{32}|"
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|https?://[^\s/:@]{1,80}:[^\s/@]{1,130}@|"
    rb"\b(?:token|password|api[_-]?key|secret)\s*[:=]\s*['\"]?[\w+/=-]{24,}|"
    rb"(?:[a-z]:[\\/]users[\\/]|/home/)[\w.-]{1,80}[\\/]"
)


def check_private(path, root):
    data = normal(path).read_bytes()
    lower = data.lower()
    for v in (os.environ.get("USERPROFILE"), str(root), str(root.parent)):
        if v:
            for variant in {v, v.replace("\\", "/")}:
                for enc in ("utf8", "utf-16-le"):
                    require(variant.encode(enc).lower() not in lower, "Local path in " + path.name)
    if path.suffix.lower() not in {".exe", ".dll", ".pyd", ".png", ".qm", ".zip", ".wav"}:
        if path.suffix == ".py" and path.name.startswith("test_"):
            # Explicitly synthetic paths used to exercise report redaction.
            for fixture in (b"/" + b"home/hidden/", b"C:\\Users\\private\\", b"/" + b"home/hidden\\n"):
                data = data.replace(fixture, b"[fixture]")
        require(not SECRET.search(data), "Check sensitive patterns in " + path.name)


def verify_app(src, app, root, venv):
    pins = manifest(src / "installer/runtime.sha256")
    expect = {k: h for k, h in pins.items() if not k.startswith("_internal/assets/")}
    for rel, source in resources(src).items():
        expect[rel] = digest(source)
    for name in ("Godot-Lantern.exe", "_internal/base_library.zip"):
        expect[name] = digest(app / name)
    actual = hashes(app)
    exact(actual, expect, "Windows payload")
    for needed in ("probes/lantern_probe.gd", "probes/sts2/Measure.cs", "probes/sts2/global.json",
                   "LICENSE", "licenses/Python.txt", "licenses/LGPL-3.0-only.txt",
                   "licenses/GPL-3.0-only.txt", "qt-python-mesa/README.md",
                   "licenses/Qt-6.12.1/README.md", "licenses/INNO-LICENSE.txt",
                   "RELINK.md", "WINDOWS-TERMS.txt", "licenses/PySide6.cdx.json"):
        require(needed in actual, "Missing " + needed)
    site = venv / "Lib/site-packages"
    for name, original in (
        ("Python.txt", Path(sys.base_prefix) / "LICENSE.txt"),
        ("PyInstaller.txt", site / "pyinstaller-6.22.3.dist-info/licenses/COPYING.txt"),
        ("PySide6.cdx.json", site / "pyside6_essentials-6.12.1.dist-info/sboms/pyside6-essentials-6.12.1.cdx.json"),
        ("../qt-python-mesa/qt-python/Shiboken6.cdx.json",
         site / "shiboken6-6.12.1.dist-info/sboms/shiboken6-6.12.1.cdx.json"),
    ):
        require((app / "licenses" / name).read_bytes().replace(b"\r\n", b"\n") ==
                original.read_bytes().replace(b"\r\n", b"\n"), "Notice or SBOM mismatch: " + name)
    with zipfile.ZipFile(app / "_internal/base_library.zip") as z:
        require(nameset(z.namelist()) == set((src / "installer/base-library.txt").read_text("utf8").splitlines())
                and z.testzip() is None, "Invalid standard library")
    for file in files(app):
        check_private(file, root)
    return actual
