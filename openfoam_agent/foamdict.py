"""Read and edit OpenFOAM dictionary files (controlDict, fvSolution, 0/U, ...).

The syntax is C++-like: ``keyword value;`` entries, ``{ }`` sub-dictionaries,
``( )`` lists, ``//`` and ``/* */`` comments, ``#include``-style directives,
and keywords that may contain balanced parentheses such as ``div(phi,U)``.

The parser keeps the position of every entry, so one value can be changed in
place while the rest of the file (comments, layout) stays exactly as it was.
Field files with large ``nonuniform`` lists are read with the fast readers at
the end of this module instead.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from .errors import FoamSyntaxError

_PUNCT = set("{}();[]")


@dataclass
class Token:
    kind: str  # "word", "string", "punct" or "directive"
    text: str
    start: int
    end: int


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise FoamSyntaxError(f"line {_line(text, i)}: comment '/*' is never closed")
            i = j + 2
        elif c == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            tokens.append(Token("directive", text[i:j].strip(), i, j))
            i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise FoamSyntaxError(f"line {_line(text, i)}: string is never closed")
            tokens.append(Token("string", text[i:j + 1], i, j + 1))
            i = j + 1
        elif c in _PUNCT:
            tokens.append(Token("punct", c, i, i + 1))
            i += 1
        else:
            # A word ends at whitespace or punctuation, but may contain balanced
            # parentheses (div(phi,U)). A list size prefix like 3(1 2 3) is not a word.
            j, depth = i, 0
            while j < n:
                ch = text[j]
                if ch.isspace() or ch in '{};"[]':
                    break
                if ch == "(":
                    if text[i:j].isdigit():
                        break
                    depth += 1
                elif ch == ")":
                    if depth == 0:
                        break
                    depth -= 1
                j += 1
            tokens.append(Token("word", text[i:j], i, j))
            i = j
    return tokens


class FoamDict(dict):
    """A parsed dictionary: keyword -> raw value text (str) or FoamDict.

    `spans[key]` = (entry start, entry end, value start, value end) in the file.
    `open`/`close` are the positions of this sub-dictionary's braces.
    """

    def __init__(self) -> None:
        super().__init__()
        self.spans: dict[str, tuple[int, int, int, int]] = {}
        self.regex_keys: set[str] = set()
        self.directives: list[str] = []
        self.open: int | None = None
        self.close: int | None = None
        self.depth = 0

    def lookup(self, name: str):
        """Value for `name`, also trying quoted regex keywords like "(k|epsilon)"."""
        name = name.strip('"')
        if name in self:
            return self[name]
        for key in reversed(list(self.keys())):
            if key in self.regex_keys:
                try:
                    if re.fullmatch(key, name):
                        return self[key]
                except re.error:
                    continue
        return None


def parse(text: str) -> FoamDict:
    tokens = tokenize(text)
    root, i = _parse_entries(text, tokens, 0, depth=0)
    if i < len(tokens):
        raise FoamSyntaxError(f"line {_line(text, tokens[i].start)}: unexpected '}}' (one brace too many)")
    return root


def _parse_entries(text: str, toks: list[Token], i: int, depth: int) -> tuple[FoamDict, int]:
    d = FoamDict()
    d.depth = depth
    n = len(toks)
    while i < n:
        t = toks[i]
        if t.kind == "punct" and t.text == "}":
            return d, i  # parse() reports a stray '}' at the top level
        if t.kind == "directive":
            d.directives.append(t.text)
            i += 1
            continue
        if t.kind == "punct" and t.text == ";":
            i += 1
            continue
        if t.kind == "punct":
            raise FoamSyntaxError(f"line {_line(text, t.start)}: expected a keyword, found '{t.text}'")
        key = t.text[1:-1] if t.kind == "string" else t.text
        if t.kind == "string":
            d.regex_keys.add(key)
        i += 1
        if i >= n:
            raise FoamSyntaxError(f"line {_line(text, t.start)}: keyword '{key}' has no value")
        if toks[i].kind == "punct" and toks[i].text == "{":
            sub, j = _parse_entries(text, toks, i + 1, depth + 1)
            if j >= n:
                raise FoamSyntaxError(
                    f"line {_line(text, toks[i].start)}: the '{{' of '{key}' is never closed")
            sub.open, sub.close = toks[i].start, toks[j].start
            d[key] = sub
            d.spans[key] = (t.start, toks[j].end, toks[i].start, toks[j].end)
            i = j + 1
            continue
        level, j = 0, i
        while j < n:
            tj = toks[j]
            if tj.kind == "punct":
                if tj.text in "([":
                    level += 1
                elif tj.text in ")]":
                    level -= 1
                elif tj.text == ";" and level == 0:
                    break
                elif tj.text in "{}" and level == 0:
                    raise FoamSyntaxError(
                        f"line {_line(text, t.start)}: entry '{key}' is not terminated by ';'")
            j += 1
        if j >= n:
            raise FoamSyntaxError(f"line {_line(text, t.start)}: entry '{key}' is not terminated by ';'")
        if j > i:
            vstart, vend = toks[i].start, toks[j - 1].end
        else:
            vstart = vend = toks[j].start
        d[key] = text[vstart:vend]
        d.spans[key] = (t.start, toks[j].end, vstart, vend)
        i = j + 1
    return d, i


def split_path(path: str) -> list[str]:
    """'a/"(k|epsilon)"/c' -> ['a', '(k|epsilon)', 'c']: regex keywords are stored unquoted."""
    return [k.strip('"') for k in path.split("/") if k.strip('"')]


def get(d: FoamDict, path: str, default=None):
    """Entry at 'a/b/c' (keywords separated by '/'), or `default`."""
    node = d
    for key in split_path(path):
        if not isinstance(node, FoamDict):
            return default
        node = node.lookup(key)
        if node is None:
            return default
    return node


# --- editing -----------------------------------------------------------------

def _walk(root: FoamDict, keys: list[str]) -> FoamDict:
    node = root
    for k in keys:
        sub = node.get(k)
        if not isinstance(sub, FoamDict):
            what = "is not a sub-dictionary" if k in node else "does not exist"
            raise KeyError(f"'{k}' {what}")
        node = sub
    return node


def _indent(depth: int) -> str:
    return "    " * depth


def _insert(text: str, parent: FoamDict, block: str) -> str:
    """Insert `block` (complete lines) as the last entry of `parent`."""
    if parent.close is None:  # top level: before the closing banner comment, if any
        m = re.search(r"\n// \*{10,}.*\*+ //\s*$", text)
        pos = m.start() + 1 if m else len(text)
        prefix = "" if text[:pos].endswith("\n") else "\n"
        return text[:pos] + prefix + block + "\n" + text[pos:]
    line_start = text.rfind("\n", 0, parent.close) + 1
    if text[line_start:parent.close].strip() == "":
        return text[:line_start] + block + text[line_start:]
    # closing brace shares its line with other text: put the entry just before it
    return text[:parent.close] + " " + block.strip() + " " + text[parent.close:]


def _quote(key: str) -> str:
    """Regular-expression keywords such as (k|epsilon) must be quoted in OpenFOAM files."""
    if not key.startswith('"') and ("|" in key or "*" in key or key.startswith("(")):
        return f'"{key}"'
    return key


def format_entry(key: str, value: str, depth: int) -> str:
    return f"{_indent(depth)}{_quote(key):<15} {value};\n"


def format_dict(key: str, entries: dict[str, str], depth: int) -> str:
    pad = _indent(depth)
    body = "".join(format_entry(k, v, depth + 1) for k, v in entries.items())
    return f"{pad}{key}\n{pad}{{\n{body}{pad}}}\n"


def set_entry(text: str, path: str, value: str) -> str:
    """Return `text` with the entry at `path` set to the raw `value` (no ';')."""
    keys = split_path(path)
    root = parse(text)
    parent = _walk(root, keys[:-1])
    key = keys[-1]
    if key in parent:
        if isinstance(parent[key], FoamDict):
            raise KeyError(f"'{path}' is a sub-dictionary, not a value")
        _, _, vs, ve = parent.spans[key]
        if vs == ve:  # empty value: keep one space after the keyword
            return text[:vs] + " " + value + text[ve:]
        return text[:vs] + value + text[ve:]
    return _insert(text, parent, format_entry(key, value, parent.depth))


def set_dict(text: str, path: str, entries: dict[str, str]) -> str:
    """Replace (or create) the sub-dictionary at `path` with `entries`."""
    keys = split_path(path)
    root = parse(text)
    parent = _walk(root, keys[:-1])
    key = keys[-1]
    depth = parent.depth
    block = format_dict(key, entries, depth)
    if key in parent:
        es, ee, _, _ = parent.spans[key]
        line_start = text.rfind("\n", 0, es) + 1
        if text[line_start:es].strip() == "":
            es = line_start
        end = ee + 1 if ee < len(text) and text[ee] == "\n" else ee
        return text[:es] + block + text[end:]
    return _insert(text, parent, block)


def remove_entry(text: str, path: str) -> str:
    keys = split_path(path)
    parent = _walk(parse(text), keys[:-1])
    key = keys[-1]
    if key not in parent:
        raise KeyError(f"'{path}' does not exist")
    es, ee, _, _ = parent.spans[key]
    line_start = text.rfind("\n", 0, es) + 1
    if text[line_start:es].strip() == "":
        es = line_start
        if ee < len(text) and text[ee] == "\n":
            ee += 1
    return text[:es] + text[ee:]


# --- values ------------------------------------------------------------------

def to_float(raw) -> float | None:
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def parse_uniform(raw: str | None):
    """'uniform 1.5' -> 1.5, 'uniform (10 0 0)' -> [10.0, 0.0, 0.0], otherwise None."""
    if not isinstance(raw, str):
        return None
    m = re.fullmatch(r"\s*uniform\s+\(([^()]*)\)\s*", raw)
    if m:
        try:
            return [float(x) for x in m.group(1).split()]
        except ValueError:
            return None
    m = re.fullmatch(r"\s*uniform\s+(\S+)\s*", raw)
    return to_float(m.group(1)) if m else None


def format_vector(v) -> str:
    return "(" + " ".join(f"{float(x):g}" for x in v) + ")"


# --- fast readers for field files and the mesh boundary file -------------------

_LIST_RE = re.compile(r"nonuniform\s+List<(\w+)>\s*(\d+)\s*\(")


def _read_list(text: str, start: int) -> np.ndarray:
    m = _LIST_RE.search(text, start)
    if m is None:
        raise FoamSyntaxError("no nonuniform list found")
    kind, n = m.group(1), int(m.group(2))
    body_start = m.end()
    if kind == "scalar":
        end = text.index(")", body_start)
        return np.array(text[body_start:end].split(), dtype=float)[:n]
    if kind == "vector":
        # n vectors "(x y z)" followed by the closing ")" of the list
        vals = re.findall(r"\(([^()]+)\)", text[body_start:body_start + n * 80 + 100])
        if len(vals) < n:  # very long lines: fall back to scanning the whole rest
            vals = re.findall(r"\(([^()]+)\)", text[body_start:])
        return np.array([v.split() for v in vals[:n]], dtype=float)
    raise FoamSyntaxError(f"unsupported list type List<{kind}>")


def _uniform_or_list(text: str, start: int, end: int):
    seg = text[start:end]
    m = re.search(r"\b(?:internalField|value)\s+uniform\s+(\([^()]*\)|\S+?)\s*;", seg)
    if m and (not _LIST_RE.search(seg) or m.start() < _LIST_RE.search(seg).start()):
        v = m.group(1)
        return np.array(v.strip("()").split(), dtype=float) if v.startswith("(") else float(v)
    return _read_list(text, start)


def read_internal_field(path) -> np.ndarray | float:
    """internalField of a field file: an array for nonuniform data, else the value."""
    text = open(path).read()
    i = text.index("internalField")
    j = text.find("boundaryField", i)
    return _uniform_or_list(text, i, len(text) if j < 0 else j)


def read_boundary_value(path, patch: str):
    """`value` of one patch in boundaryField (array or uniform value)."""
    text = open(path).read()
    b = text.index("boundaryField")
    m = re.search(r"\n\s*" + re.escape(patch) + r"\s*\n?\s*\{", text[b:])
    if m is None:
        raise FoamSyntaxError(f"patch '{patch}' not found in {path}")
    start = b + m.end()
    depth, k = 1, start
    while depth and k < len(text):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        k += 1
    return _uniform_or_list(text, start, k)


def read_patches(case_dir) -> dict[str, dict]:
    """Patches of constant/polyMesh/boundary: name -> {type, nFaces, startFace}."""
    from pathlib import Path
    path = Path(case_dir) / "constant" / "polyMesh" / "boundary"
    if not path.exists():
        return {}
    text = path.read_text()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = text[text.index("}", text.index("FoamFile")) + 1:] if "FoamFile" in text else text
    patches = {}
    for name, body in re.findall(r"([\w.:-]+)\s*\{([^{}]*)\}", text):
        info = dict(re.findall(r"(\w+)\s+([^;]+);", body))
        patches[name] = {"type": info.get("type"),
                         "nFaces": int(info["nFaces"]) if "nFaces" in info else None,
                         "startFace": int(info["startFace"]) if "startFace" in info else None}
    return patches
