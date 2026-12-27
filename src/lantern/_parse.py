"""Bounded, non-executing text heuristics. Keep candidates, never source lines."""

import csv
import json
import posixpath
import re
from threading import Lock
from urllib.parse import unquote

from .safe_paths import InputLimitError, valid_part

GROUPS = {
    "Scene": "tscn scn",
    "Resource": "tres res theme material mesh anim atlastex",
    "Script": "gd cs",
    "Image": "png jpg jpeg webp svg bmp tga dds exr hdr",
    "Audio": "wav ogg mp3",
    "Model": "glb gltf obj fbx dae blend",
    "Shader": "gdshader gdshaderinc shader",
    "Font": "ttf otf woff woff2",
    "Config": "json cfg csv godot ini gdextension",
}
KINDS = {
    suffix: kind for kind, suffixes in GROUPS.items() for suffix in suffixes.split()
}
TEXT = {
    "tscn",
    "tres",
    "gd",
    "cs",
    "gdshader",
    "gdshaderinc",
    "shader",
    "json",
    "cfg",
    "csv",
    "godot",
    "ini",
    "gdextension",
    "gltf",
    "obj",
}
UID = re.compile(r"uid://[a-z0-9]+")
REF = re.compile(r"""(?P<q>["'])(?P<value>(?:\\.|(?!(?P=q))[^\\])*)(?P=q)""")
PATH_ATTR = re.compile(r'\bpath\s*=\s*"([^"]+)"')
UID_ATTR = re.compile(r'\buid\s*=\s*"(uid://[a-z0-9]+)"')
CLASS = re.compile(r"^\s*(?:@icon\([^)]*\)\s*)?class_name\s+(\w+)")
TOKEN = re.compile(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#|//|/\*|;""")
NAME = re.compile(r'config/name\s*=\s*"([^"]+)"')
VERSION = re.compile(r'config/features\s*=.*?"(4\.\d+(?:\.\d+)?)"')
INCLUDE = re.compile(r'^\s*#\s*include\s+"([^"]+)"')
LOAD = re.compile(
    r"\b(?P<call>preload|load|Load(?:<[^>]*>)?)\s*\(\s*$|\bextends\s+$"
)
URI = re.compile(r'"uri"\s*:\s*"([^"]+)"')


def normalize(path: str, base: str = "") -> str | None:
    """Return a relative resource key. Never probe a filesystem path from source text."""
    path = path.replace("\\/", "/").replace("\\", "/")
    if path.startswith("res://"):
        path, base = path[6:], ""
    if not path or len(path) + len(base) > 32767 or path.startswith("/"):
        return None
    for part in (base + "/" + path).split("/"):
        if part not in {"", ".", ".."} and not valid_part(part):
            return None
    key = posixpath.normpath(posixpath.join(base, path))
    if key in {".", ".."} or key.startswith(("/", "../")):
        return None
    return key


def clean_line(line, ext, in_block=False):
    if ext not in {
        "gd",
        "cs",
        "gdshader",
        "gdshaderinc",
        "shader",
        "tscn",
        "tres",
        "cfg",
        "ini",
        "godot",
        "gdextension",
    }:
        return line, False
    if in_block:
        if "*/" not in line:
            return "", True
        line = line.split("*/", 1)[1]
    if ext == "gd":
        comments = ("#",)
    elif ext in {"cs", "gdshader", "gdshaderinc", "shader"}:
        comments = ("//", "/*")
    else:
        comments = (";", "#")
    start = 0
    out = []
    while True:
        match = TOKEN.search(line, start)
        if not match:
            return "".join(out) + line[start:], False
        token = match[0]
        if token in comments:
            out.append(line[start : match.start()])
            if token != "/*":
                return "".join(out), False
            finish = line.find("*/", match.end())
            if finish == -1:
                return "".join(out), True
            start = finish + 2
            continue
        out.append(line[start : match.end()])
        start = match.end()


# Keep an incomplete graph out of the snapshot history. Both fresh and
# reused files consume the same scan budget, including sidecar aliases.
FILE_REFS = 65_536
FILE_BYTES = 4 << 20
SCAN_REFS = 500_000
SCAN_BYTES = 64 << 20
SCAN_LINES = 20_000_000


class ReferenceBudget:
    def __init__(self):
        self.count = self.size = self.lines = 0
        self.lock = Lock()

    def charge_lines(self, n):
        with self.lock:
            self.lines += n
            if self.lines > SCAN_LINES:
                raise InputLimitError(
                    f"文本行数超限，请缩小范围 / Text scan limit: {SCAN_LINES} lines"
                )

    def reserve(self, count, size):
        with self.lock:
            if self.count + count > SCAN_REFS or self.size + size > SCAN_BYTES:
                raise InputLimitError(
                    "工程引用过多，请缩小扫描范围 / Project reference limit exceeded"
                )
            self.count += count
            self.size += size


class FileBudget:
    def __init__(self, budget):
        self.budget = budget
        self.count = self.size = 0

    def add(self, *parts):
        size = sum(len(part.encode("utf8")) for part in parts)
        if self.count >= FILE_REFS or self.size + size > FILE_BYTES:
            raise InputLimitError(
                "文件引用过多，请排除大型文件后重扫 / File reference limit exceeded"
            )
        self.budget.reserve(1, size)
        self.count += 1
        self.size += size

    def restore(self, cache, *, charged=False):
        self.count, self.size = cache["ref_cost"]
        if self.count > FILE_REFS or self.size > FILE_BYTES:
            raise InputLimitError("文件引用过多 / File reference limit exceeded")
        if not charged:
            self.budget.reserve(self.count, self.size)


class Reader:
    def __init__(self, key, ext, budget):
        self.budget = budget
        self.key = key
        self.ext = ext
        self.base = posixpath.dirname(key)
        self.class_name = ""
        self.name = ""
        self.version = ""
        self.uid = ""
        self.paths = set()
        self.imports = set()
        self.errors = set()
        self.block = False
        self.header = False
        self.entries = set()
        self.section = ""
        self.entry = False

    def add(self, literal, fallback="", relative=False):
        if UID.fullmatch(literal):
            path = ""
            uid = literal
        else:
            uid = fallback
            path = normalize(literal, self.base if relative else "")
            if not path:
                self.errors.add("Invalid or external resource path")
                return
        if (path, uid) not in self.paths:
            self.budget.add(path, uid)
            self.paths.add((path, uid))
        if self.entry:
            self.entries.add((path, uid))

    def sidecar(self, line, ext):
        if ext == "uid":
            if UID.fullmatch(line.strip()):
                self.uid = line.strip()
            return
        uid = UID_ATTR.search(line)
        if line.lstrip().startswith("uid") and uid:
            self.uid = uid[1]
        for match in REF.finditer(line):
            if match["value"].startswith("res://.godot/imported/"):
                target = normalize(match["value"])
                if target and target not in self.imports:
                    self.budget.add(target)
                    self.imports.add(target)

    def line(self, line):
        ext = self.ext
        line, self.block = clean_line(line, ext, self.block)
        line = line.strip()
        if not line:
            return
        if ext in {"tscn", "tres"}:
            if line.startswith(("[gd_scene", "[gd_resource")):
                self.header = True
                if match := UID_ATTR.search(line):
                    self.uid = match[1]
                return
            if line.startswith("[ext_resource"):
                uid = UID_ATTR.search(line)
                path = PATH_ATTR.search(line)
                if path:
                    self.add(path[1], uid[1] if uid else "", True)
                elif uid:
                    self.add(uid[1])
                else:
                    self.errors.add("Invalid external resource declaration")
                return
        if self.key == "project.godot":
            if line.startswith("["):
                self.section = line
            self.entry = self.section == "[autoload]" or line.startswith(
                "run/main_scene"
            )
            if match := NAME.match(line):
                self.name = match[1]
                return
            if match := VERSION.match(line):
                self.version = match[1]
                return
        if ext == "gd" and (decl := CLASS.match(line)):
            self.class_name = decl[1]
        if ext in {"gdshader", "gdshaderinc", "shader"} and (
            include := INCLUDE.match(line)
        ):
            self.add(include[1], relative=True)
            return
        if ext == "gltf":
            for match in URI.finditer(line):
                if not match[1].startswith("data:"):
                    self.add(unquote(match[1]), relative=True)
            return
        if ext == "obj":
            if line.startswith("mtllib "):
                self.add(line[7:].strip(), relative=True)
            return
        if ext == "csv":
            try:
                for field in next(csv.reader([line])):
                    if field.strip().startswith(("res://", "uid://")):
                        self.add(field.strip())
            except (csv.Error, StopIteration):
                self.errors.add("Invalid CSV row")
            return
        if ext in {"cfg", "ini", "godot"}:
            raw = line.partition("=")[2].strip()
            if raw.startswith(("res://", "uid://")):
                self.add(raw)
                return
        for match in REF.finditer(line):
            value = match["value"].replace("\\/", "/")
            if ext == "json" and "\\" in value:
                try:
                    value = json.loads(match[0])
                    value.encode("utf-8")
                except (ValueError, UnicodeError):
                    self.errors.add("Invalid JSON string")
                    continue
            if value.startswith(("*res://", "*uid://")):
                value = value[1:]
            if value.startswith("uid://"):
                if UID.fullmatch(value):
                    self.add(value)
                else:
                    self.errors.add("Unresolved UID expression")
                continue
            if value.startswith("user://"):
                continue
            relative = False
            if not value.startswith("res://"):
                if ext not in {"gd", "cs"}:
                    continue
                call = LOAD.search(line[max(0, match.start() - 100) : match.start()])
                if not call:
                    continue
                # Runtime load() uses res://. GDScript preload and extends
                # resolve relative to the script that declares them.
                relative = call["call"] in ("preload", None)
            if (
                line[match.end() : match.end() + 30].lstrip().startswith(("+", "%"))
                or any(item in value for item in ("%s", "%d", "{", "}", "*", "?"))
                or value.endswith("/")
                or not posixpath.splitext(value)[1]
            ):
                self.errors.add("Computed or directory path; runtime check needed")
                continue
            self.add(value, relative=relative)

    def result(self):
        if self.ext in {"tscn", "tres"} and not self.header:
            self.errors.add("Missing Godot resource header")
        if self.block:
            self.errors.add("Unclosed comment")
        if self.uid or self.class_name:
            self.budget.add(self.uid, self.class_name)
        return {
            "ref_cost": [self.budget.count, self.budget.size],
            "uid": self.uid,
            "class": self.class_name,
            "name": self.name,
            "version": self.version,
            "paths": [list(pair) for pair in sorted(self.paths)],
            "entries": [list(pair) for pair in sorted(self.entries)],
            "imports": sorted(self.imports),
            "errors": sorted(self.errors),
        }
