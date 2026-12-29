"""Bounded GDScript load hints. No evaluation, filesystem access, or graph edges."""

import io
import tokenize

from . import _parse

MAX_TEXT = 256 * 1024
_MAX_TOKENS = 32_768
_MAX_CALLS = 256
_MAX_ITEMS = 128
_MAX_PATH = 1024


class LimitExceeded(ValueError):
    """The caller should report limited inference, not a partial candidate list."""


def _lex(text):
    # Only use the shared lexical subset (comments, quoted strings, grouping
    # and physical source locations). Python syntax and values are never parsed.
    tokens, pairs, stack = [], {}, []
    valid = True
    skip = {tokenize.COMMENT, tokenize.NL, tokenize.INDENT, tokenize.DEDENT}
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in skip:
                continue
            if len(tokens) >= _MAX_TOKENS or len(stack) > 64:
                raise LimitExceeded
            if token.type == getattr(tokenize, "FSTRING_START", None) or (
                token.type == tokenize.ERRORTOKEN and token.string in ("'", '"')
            ):
                valid = False
                break
            if token.type in (tokenize.NEWLINE, tokenize.ENDMARKER):
                token = token._replace(string=";")
            if token.string in ("(", "[", "{"):
                stack.append(len(tokens))
            elif token.string in (")", "]", "}"):
                if not stack:
                    valid = False
                    break
                start = stack.pop()
                if tokens[start].string + token.string not in ("()", "[]", "{}"):
                    valid = False
                    break
                pairs[start] = len(tokens)
            tokens.append(token)
    except (tokenize.TokenError, SyntaxError, UnicodeError):
        valid = False
    return tokens, pairs, valid and not stack


def _literal(word):
    if word[:1] not in ("'", '"') or word.startswith(word[0] * 3):
        return None
    value = word[1:-1].replace("\\'", "'").replace('\\"', '"')
    if "\\" not in value and len(value) <= _MAX_PATH:
        return value
    return None


def _array(words, start, pairs):
    if words[start : start + 5] == [":", "Array", "[", "String", "]"]:
        start += 5
    elif words[start : start + 2] == [":", "Array"]:
        start += 2
    if words[start] not in ("=", ":=") or words[start + 1] != "[":
        return None
    end = pairs.get(start + 1)
    if not end or end - start > 2 * _MAX_ITEMS + 2 or words[end + 1] != ";":
        return None
    body = words[start + 2 : end]
    if any(w != "," for w in body[1::2]):
        return None
    items = [_literal(w) for w in body[::2]]
    return items if items and None not in items else None


def _index_constant(words, i):
    if words[i : i + 2] == [":", "int"]:
        i += 2
    if words[i] not in ("=", ":="):
        return None
    negative = words[i + 1] == "-"
    i += 2 if negative else 1
    value = words[i]
    if words[i + 1] == ";" and value.isascii() and value.isdecimal() and len(value) <= 9:
        return int(value) * (-1 if negative else 1)
    return None


def _symbols(tokens, words, pairs):
    arrays, indices, shadowed = {}, {}, set()
    for i, t in enumerate(tokens):
        word, name = words[i : i + 2]
        if word == "const":
            # A duplicate or local binding makes this name uncertain file-wide.
            if not name.isidentifier() or t.start[1] or name in indices:
                shadowed.add(name)
                indices[name] = None
            else:
                # A known const must never fall back to an unknown variable index.
                indices[name] = _index_constant(words, i + 2)
                if items := _array(words, i + 2, pairs):
                    arrays[name] = items
        if word in {"var", "for", "class", "class_name", "signal", "enum", "func"}:
            shadowed.add(name)
        if word == "func":
            start = i + 1 if name == "(" else i + 2
            end = pairs.get(start, start)
            j = start + 1
            while j < end:
                if j == start + 1 or words[j - 1] == ",":
                    shadowed.add(words[j])
                j = pairs.get(j, j) + 1
    for name in shadowed & indices.keys():
        indices[name] = None
        arrays.pop(name, None)
    return arrays, indices, shadowed | indices.keys()


def _paths(args, arrays, indices):
    """Resolve one array subscript surrounded by literal concatenations."""
    pieces, values, i = [""], None, 0
    while i < len(args):
        literal = _literal(args[i])
        if literal is not None:
            pieces[-1] += literal
            i += 1
        elif values is None and args[i] in arrays and args[i + 1 : i + 2] == ["["]:
            values = arrays[args[i]]
            i += 2
            negative = args[i : i + 1] == ["-"]
            i += negative
            if i + 1 >= len(args) or args[i + 1] != "]":
                return []
            key = args[i]
            index = None
            if key.isascii() and key.isdecimal() and len(key) <= 9:
                index = int(key) * (-1 if negative else 1)
            elif key in indices:
                index = indices[key]
                if negative or index is None:
                    return []
            elif (
                negative
                or not key.isidentifier()
                or key in {"true", "false", "null", "self"}
            ):
                return []
            if index is not None:
                if not -len(values) <= index < len(values):
                    return []
                values = [values[index]]
            pieces.append("")
            i += 2
        else:
            return []
        if i == len(args):
            break
        if args[i] != "+" or i + 1 == len(args):
            return []
        i += 1
    if not values:
        return []
    paths = {}
    for item in values:
        path = pieces[0] + item + pieces[1]
        if (
            len(path) > _MAX_PATH
            or not path.startswith("res://")
            or _parse.normalize(path) != path[6:]
        ):
            return []
        paths[path[6:]] = None
    return list(paths)


def infer(text: str) -> list[tuple[int, list[str]]]:
    """Return (load line, possible paths). Empty paths mean unsupported syntax."""
    if len(text) > MAX_TEXT:
        raise LimitExceeded
    if "load" not in text or "\0" in text:
        return []
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    tokens, pairs, valid = _lex(text)
    words = [t.string for t in tokens] + [";"] * 4
    arrays, indices, shadowed = _symbols(tokens, words, pairs)
    output = []
    total = 0
    for i, token in enumerate(tokens):
        if token.string != "load" or words[i + 1] != "(":
            continue
        if words[i - 1] == ".":
            if words[i - 2] != "ResourceLoader" or words[i - 3] in (".", "$", "%", "/"):
                continue
            if "ResourceLoader" in shadowed:
                continue
        elif words[i - 1] in ("func", "$", "%", "@") or "load" in shadowed:
            continue
        end = pairs.get(i + 1)
        if (
            end
            and tokens[i + 2].type == tokenize.STRING
            and words[i + 3] in (")", ",")
        ):
            continue
        paths = []
        if valid and end and end - i <= 64:
            if words[i - 1] == ".":  # ResourceLoader has optional hints and cache mode.
                j = i + 2
                while j < end and words[j] != ",":
                    j = pairs.get(j, j) + 1
                end = j
            paths = _paths(words[i + 2 : end], arrays, indices)
        total += sum(len(path) for path in paths)
        if len(output) >= _MAX_CALLS or total > 128 * 1024:
            raise LimitExceeded
        output.append((token.start[0], paths))
    return output
