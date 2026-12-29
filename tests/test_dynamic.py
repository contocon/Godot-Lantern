"""Only infer finite load candidates. The graph owns existence checks."""

import pytest

from lantern import dynamic

NAMES = 'const FILES = ["灯 标", "B", "灯 标"]\n'
CALL = 'load("res://music/" + FILES[index] + ".ogg")'
MATCHES = ["music/灯 标.ogg", "music/B.ogg"]


def test_multiline_and_source_locations():
    script = '''extends Node
const FILES: Array[String] = [
    "灯 标", # load(ignore)
    'B',
]
func pick(index: int):
    return load(
        "res://" + "music/" +
        FILES[index] +
        ".ogg"
    )
'''
    assert dynamic.infer("\ufeff" + script.replace("\n", "\r\n")) == [(7, MATCHES)]
    assert dynamic.infer(NAMES + CALL + "; load(other)") == [(2, MATCHES), (2, [])]


def test_only_declared_members_and_one_integer_index():
    source = """const TRACKS := ['res://music/dawn.ogg', "res://fx/#雨.ogg",]
func demo():
    ResourceLoader.load(TRACKS[-1], "AudioStream", ResourceLoader.CACHE_MODE_REUSE)
    load(TRACKS[0])
    load(TRACKS[2])
"""
    assert dynamic.infer(source) == [
        (3, ["fx/#雨.ogg"]),
        (4, ["music/dawn.ogg"]),
        (5, []),
    ]


@pytest.mark.parametrize(
    "header, expected",
    [
        ("const PICK := 0", ["music/灯 标.ogg"]),
        ("const PICK: int = -2", ["music/B.ogg"]),
        ("const PICK = 3", []),
        ("const PICK := -4", []),
        ("const PICK := 0 + 1", []),
        ('const PICK = "0"', []),
        ("const PICK := 0\nconst PICK := 1", []),
        ("const PICK := 0\nfunc pick(PICK):", []),
    ],
)
def test_named_const_index_never_expands_to_all_members(header, expected):
    func = "" if header.endswith(":") else "\nfunc demo():"
    source = NAMES + header + func + "\n    " + CALL.replace("index", "PICK")
    assert dynamic.infer(source) == [(len(source.splitlines()), expected)]


def test_ignore_literals_non_global_calls_and_comments():
    source = '''# load(unknown)
var note = "load(other)"
var long_text = """
load("res://music/" + FILES[i] + ".ogg")
"""
var escaped = "quoted \\"load(ignored)\\""
load("res://music/literal.ogg")
ResourceLoader.load("res://music/literal.ogg", "AudioStream")
preload(unknown)
my_load(unknown)
node.load(path)
node.ResourceLoader.load(path)
$Node.load(path)
$Root/ResourceLoader.load(path)
'''
    assert not dynamic.infer(source)
    assert not dynamic.infer("func load(path): pass\nfunc test(): load(other)")
    assert not dynamic.infer("var ResourceLoader = node\nResourceLoader.load(path)")
    assert not dynamic.infer('var note = f"{load(path)}"')


@pytest.mark.parametrize(
    "header",
    [
        'var FILES = ["file"]',
        'const FILES = ["a", name]',
        'const FILES = ["a"] + additional',
        'const FILES = [["nested"]]',
        'const FILES = ["a", "b" + suffix]',
        'const FILES = ["a"]\nconst FILES = ["b"]',
        'const FILES = ["a"]\nfunc pick(FILES: Array[String]):',
        'const FILES = ["a"]\nfunc test():\n    var FILES = ["other"]',
        'const FILES = ["a"]\nfunc test():\n    for FILES in groups:',
    ],
)
def test_ambiguous_or_nonliteral_binding(header):
    source = header + "\n    " + CALL
    assert dynamic.infer(source) == [(len(source.splitlines()), [])]


@pytest.mark.parametrize(
    "expression",
    [
        "get_path(index)",
        '"res://music/" + FILES[get_index()] + ".ogg"',
        '"res://music/" + FILES[other[i]] + ".ogg"',
        '"res://music/" + FILES[index + 1] + ".ogg"',
        '"res://music/" + FILES[index] + FILES[i] + ".ogg"',
        '"res://%s.ogg" % FILES[index]',
        '"music/" + FILES[index] + ".ogg"',
        '"res://../" + FILES[index] + ".ogg"',
        '"user://music/" + FILES[index] + ".ogg"',
        '"res://music/" + FILES[i] + ".ogg" if a else other',
    ],
)
def test_unsupported_expression_keeps_only_location(expression):
    assert dynamic.infer(NAMES + "load(" + expression + ")") == [(2, [])]


def test_no_partial_set_for_unsafe_or_escaped_item():
    for item in ["../out", "foo//bar", "D:/outside", r"\u002e", "file:other"]:
        assert dynamic.infer(f'const FILES = ["ok", "{item}"]\n' + CALL) == [(2, [])]


def test_script_budgets_do_not_return_truncated_hints(monkeypatch):
    assert not dynamic.infer(NAMES + CALL + "\0")
    with pytest.raises(dynamic.LimitExceeded):
        dynamic.infer(" " * (dynamic.MAX_TEXT + 1))
    monkeypatch.setattr(dynamic, "_MAX_CALLS", 1)
    with pytest.raises(dynamic.LimitExceeded):
        dynamic.infer(NAMES + CALL + "\n" + CALL)
    assert dynamic.infer(NAMES + CALL + "\nvar x = [") == [(2, [])]
