"""Observe successful synchronous GDScript loads in a reviewed Godot 4.5 play copy."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from .launch import check_digest
from .safe_paths import UnsafePath, checked_input, local_path

_LIMIT = 2 << 20
# Do not interpret source inside literals, node paths, comments or other receivers.
_TOKEN = re.compile(r'''#.*|"""|'{3}|["']|\w+|[^\s]''')
_RESERVED = {"var", "const", "func", "class", "signal", "enum"}
_PREFIX = {"=", ":", ",", "(", "[", "{", "return", "if", "elif", "while", "await"}


def _tokens(text):
    pos = 0
    while match := _TOKEN.search(text, pos):
        tok = match[0]
        pos = match.end()
        if tok.startswith("#"):
            continue
        if tok[0] in "\"'":
            # Raw and regular literals both escape their delimiter with a backslash.
            while pos < len(text) and not text.startswith(tok, pos):
                pos += 2 if text[pos] == "\\" else 1
            if pos >= len(text):
                raise ValueError("unterminated string")
            pos += len(tok)
            tok = "<literal>"
        yield tok, match.start()


def wrap_loads(text: str, singleton: str) -> str:
    """Retain the original call and its type, without evaluating arguments twice."""
    if "load" not in text or any(
        key in text for key in (singleton, "@tool", "get_reference_count")
    ):
        return text
    stack = []
    inserts = []
    recent = []
    count = 0
    try:
        for token, offset in _tokens(text):
            # A same-named parameter, loop variable, callable or local can change
            # the return type. Leave the entire script untouched if ambiguous.
            previous = recent[-1][0] if recent else None
            if (
                (token in {"load", "ResourceLoader"} and previous in _RESERVED)
                or (previous == "ResourceLoader" and token != ".")
                or (previous == "load" and token != "(")
            ):
                return text
            if token == "(":
                start = None
                if recent and recent[-1][0] == "load":
                    receiver = [t for t, _ in recent[-3:]]
                    n = 3 if receiver == ["ResourceLoader", ".", "load"] else 1
                    prior, index = recent[-n - 1] if len(recent) > n else ("", 0)
                    standalone = (
                        not stack
                        and prior not in {".", "\\"}
                        and "\n" in text[index:recent[-n][1]]
                    )
                    if not prior or prior in _PREFIX or standalone:
                        start = recent[-n][1]
                        count += 1
                        if count > 4096:
                            return text
                        inserts.append((start, singleton + ".observe("))
                stack.append(start)
            elif token == ")":
                if not stack:
                    return text
                if stack.pop() is not None:
                    inserts.append((offset + 1, ")"))
            recent = [*recent[-3:], (token, offset)]
    except ValueError:
        return text
    if stack or not inserts:
        return text
    parts = []
    last = 0
    for pos, value in inserts:
        parts.extend((text[last:pos], value))
        last = pos
    return "".join([*parts, text[last:]])


def instrument_copy(folder: Path, probe: str, project_files, cancelled):
    """Only process scripts whose original bytes match the approved snapshot."""
    match = re.fullmatch(r"lantern_probe([0-9]*)\.gd", probe)
    if not match:
        raise UnsafePath("Invalid staged probe")
    singleton = "LanternProbe" + match[1]
    changes = {}
    for name, expected in project_files:
        if cancelled():
            raise InterruptedError
        if not name.endswith(".gd") or name == probe or name.startswith("addons/"):
            continue
        path = local_path(folder / name, root=folder)
        if path.lstat().st_size > _LIMIT:
            continue
        with checked_input(path, limit=_LIMIT) as src:
            before = os.fstat(src.fileno())
            original = src.read(_LIMIT + 1)
        check_digest(name, expected, hashlib.sha256(original).hexdigest())
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError:
            continue
        result = wrap_loads(text, singleton)
        if text == result:
            continue
        data = result.encode("utf-8")
        with local_path(path, root=folder).open("r+b") as dest:
            actual = os.fstat(dest.fileno())
            if (
                actual.st_nlink != 1
                or not os.path.samestat(before, actual)
                or dest.read(_LIMIT + 1) != original
            ):
                raise UnsafePath("Changed staged script")
            dest.seek(0)
            dest.write(data)
            dest.truncate()
        changes[name] = hashlib.sha256(data).hexdigest()
    return changes
