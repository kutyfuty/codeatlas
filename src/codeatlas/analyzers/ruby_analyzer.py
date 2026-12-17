"""Conservative structural analyzer for common Ruby definitions and call sites."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass

from ..models import SymbolNode
from .base import ParsedFile

_IDENTIFIER = re.compile(r"[A-Za-z_]\w*[!?]?")
_CONSTANT = re.compile(r"[A-Z]\w*")
_METHOD_HEADER = re.compile(
    r"def[ \t]+(?:(?P<receiver>self|(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*)\.)?"
    r"(?P<name>[A-Za-z_]\w*[!?=]?)(?=[ \t(;#\r\n]|\Z)"
)
_LITERAL_PATH = re.compile(r"""(['"])([A-Za-z0-9_./-]+)\1""")
_TOKENS = re.compile(
    r"""(?P<comment>^=begin(?=[ \t\n])[\s\S]*?^=end(?:[ \t][^\n]*)?(?=\n|$)|\#[^\n]*)"""
    r"""|(?P<string>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")"""
    r"""|(?P<percent>%[qQwWiIrsx][^\w\s])"""
    r"""|(?P<separator>[\n;])|[A-Za-z_]\w*[!?]?|::|&\.|<<|=>|\S""",
    re.MULTILINE,
)
_CONTROL_BLOCKS = frozenset({"if", "unless", "while", "until", "for", "case", "begin"})
_KEYWORDS = _CONTROL_BLOCKS | frozenset({
    "and", "break", "class", "def", "do", "else", "elsif", "end", "ensure", "false",
    "in", "module", "next", "nil", "not", "or", "redo", "require", "require_relative",
    "rescue", "retry", "return", "self", "super", "then", "true", "when", "yield",
})


@dataclass(slots=True)
class _Block:
    node: SymbolNode | None = None
    owner: str | None = None
    singleton: bool = False


def _percent_end(source: str, index: int, opening: str) -> int:
    """Skip a percent literal, respecting escapes and nested paired delimiters."""
    closing = {"(": ")", "[": "]", "{": "}", "<": ">"}.get(opening, opening)
    depth = 1
    while index < len(source):
        character = source[index]
        index += 1
        if character == "\\" and closing != "\\":
            index += 1
        elif character == closing:
            depth -= 1
            if depth == 0:
                return index
        elif character == opening:
            depth += 1
    return len(source)


def _statements(source: str) -> Iterator[tuple[int, int, int, list[str]]]:
    line = start = 1
    cursor = offset = depth = 0
    tokens: list[str] = []
    while match := _TOKENS.search(source, cursor):
        cursor = match.end()
        if match.lastgroup == "percent":
            cursor = _percent_end(source, cursor, match[0][-1])
        value = source[match.start():cursor]
        if match.lastgroup == "separator":
            if depth == 0 and tokens:
                yield start, line, offset, tokens
                tokens = []
        elif match.lastgroup != "comment":
            if not tokens:
                start, offset = line, match.start()
            tokens.append(value)
            if value in ("(", "["):
                depth += 1
            elif value in (")", "]"):
                depth = max(0, depth - 1)
        line += value.count("\n")
    if tokens:
        yield start, line, offset, tokens

def _require_path(tokens: list[str], rel_path: str) -> str | None:
    match tokens:
        case ["require_relative", literal] | ["require_relative", "(", literal, ")"]:
            path = _LITERAL_PATH.fullmatch(literal)
        case _:
            return None
    if not path or path[2].startswith("/"):
        return None
    target = path[2] if path[2].endswith(".rb") else path[2] + ".rb"
    relative = posixpath.normpath(posixpath.join(posixpath.dirname(rel_path), target))
    return None if relative.startswith("../") else relative


def _constant_receiver(tokens: list[str], end: int) -> str | None:
    if end < 0 or not _CONSTANT.fullmatch(tokens[end]):
        return None
    start = end
    while start >= 2 and tokens[start - 1] == "::" and _CONSTANT.fullmatch(tokens[start - 2]):
        start -= 2
    if start and tokens[start - 1] in (".", "&."):
        return None
    if start >= 2 and tokens[start - 1] == "::" and _IDENTIFIER.fullmatch(tokens[start - 2]):
        return None
    return "".join(tokens[start:end + 1])


def _find_calls(tokens: list[str], caller: SymbolNode, parsed: ParsedFile) -> None:
    for index, name in enumerate(tokens[:-1]):
        if tokens[index + 1] != "(" or name in _KEYWORDS or not _IDENTIFIER.fullmatch(name):
            continue
        previous = tokens[index - 1] if index else ""
        if previous in (".", "&."):
            if index >= 2 and tokens[index - 2] == "self":
                if caller.parent and (index == 2 or tokens[index - 3] not in (".", "&.")):
                    parsed.self_calls.setdefault(caller.id, []).append(name)
            else:
                owner = _constant_receiver(tokens, index - 2)
                if owner:
                    parsed.qualified_calls.setdefault(caller.id, []).append((owner, name))
        elif previous not in ("::", ":", "@", "$"):
            calls = parsed.self_calls if caller.kind == "method" else parsed.raw_calls
            calls.setdefault(caller.id, []).append(name)


def _definition_body(tokens: list[str]) -> list[str] | None:
    """Return the expression of an endless method, if the header has one."""
    if tokens[:1] == ["("]:
        depth = 0
        for index, token in enumerate(tokens):
            if token == "(":
                depth += 1
            elif token == ")":
                depth -= 1
                if depth == 0:
                    tokens = tokens[index + 1:]
                    break
    return tokens[1:] if tokens[:1] == ["="] else None


def analyze_ruby(source: str, rel_path: str) -> ParsedFile:
    """Find Ruby symbols and explicit calls without executing the source.

    Literal require_relative paths are interpreted relative to the current file.
    Dynamic receivers and calls without parentheses have no call edge.
    """
    parsed = ParsedFile(split_calls=True)
    symbols: dict[str, SymbolNode] = {}
    blocks: list[_Block] = []
    end_line = 1

    def symbol(name: str, kind: str, parent: str | None, separator: str = ".") -> SymbolNode:
        qualified = f"{parent}{separator}{name}" if parent else name
        node_id = f"{rel_path}::{qualified}"
        node = SymbolNode(node_id, name, kind, rel_path, "ruby", start, end_line, parent=parent)
        symbols[node_id] = node  # Ruby allows a later definition to replace the first.
        for calls in (parsed.raw_calls, parsed.self_calls, parsed.qualified_calls):
            calls.pop(node_id, None)
        return node

    for start, end_line, offset, tokens in _statements(source):
        head = tokens[0]
        if head == "__END__":
            break
        if head == "end":
            if blocks:
                block = blocks.pop()
                if block.node:
                    block.node.end_line = end_line
            continue

        scope = next((block for block in reversed(blocks) if block.owner), None)
        parent = scope.owner if scope else None
        if head in ("class", "module"):
            if scope and tokens[1:3] == ["<<", "self"]:
                blocks.append(_Block(owner=parent, singleton=True))
                continue

            offset = 2 if tokens[1:2] == ["::"] else 1
            stop = offset
            while stop < len(tokens) and _CONSTANT.fullmatch(tokens[stop]):
                stop += 1
                if tokens[stop:stop + 1] != ["::"]:
                    break
                stop += 1
            parts = tokens[offset:stop:2]
            if parts:
                prefix = [parent] if parent and offset == 1 else []
                owner = "::".join([*prefix, *parts])
                namespace, _, name = owner.rpartition("::")
                node = symbol(name, "class", namespace or None, "::")
                blocks.append(_Block(node, owner))
            else:
                blocks.append(_Block())
            continue

        if head == "def":
            header = _METHOD_HEADER.match(source, offset)
            if header is None:
                blocks.append(_Block())
                continue
            receiver, name = header["receiver"], header["name"]
            method_parent = parent
            if receiver and receiver != "self":
                method_parent = receiver.removeprefix("::")
                nested = f"{parent}::{receiver}"
                if parent and not receiver.startswith("::") and f"{rel_path}::{nested}" in symbols:
                    method_parent = nested
            singleton = bool(receiver or (scope and scope.singleton))
            node = symbol(name, "method" if method_parent else "function", method_parent,
                          "." if singleton else "#")
            name_index = tokens.index(".") + 1 if receiver else 1
            signature = tokens[name_index + 1:]
            if name.endswith("="):
                signature = signature[1:]
            expression = _definition_body(signature)
            if expression is None:
                blocks.append(_Block(node))
            else:
                _find_calls(expression, node, parsed)
            continue

        target = _require_path(tokens, rel_path)
        if target and target not in parsed.imports:
            parsed.imports.append(target)

        caller = next((block.node for block in reversed(blocks)
                       if block.node is not None and block.node.kind != "class"), None)
        if caller:
            _find_calls(tokens, caller, parsed)
        if (head in _CONTROL_BLOCKS
                or (len(tokens) > 2 and tokens[1] == "=" and tokens[2] in _CONTROL_BLOCKS)
                or ("do" in tokens and (tokens[-1] in ("do", "|")))):
            blocks.append(_Block())

    for block in blocks:
        if block.node:
            block.node.end_line = end_line
    parsed.symbols = sorted(symbols.values(), key=lambda node: node.start_line)
    return parsed
