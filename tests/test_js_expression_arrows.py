"""Regression tests for expression-bodied JavaScript and TypeScript arrows."""

from pathlib import Path

from codeatlas.scanner import scan_directory


def test_expression_arrow_is_a_symbol_and_a_cross_file_callee(tmp_path: Path) -> None:
    (tmp_path / "util.ts").write_text(
        "export const toTitle = (s: string): string => s.toUpperCase();\n",
        encoding="utf-8",
    )
    (tmp_path / "page.ts").write_text(
        "import { toTitle } from './util';\n"
        "export function render(name: string) { return toTitle(name); }\n",
        encoding="utf-8",
    )

    graph = scan_directory(tmp_path)
    by_id = {node.id: node for node in graph.nodes}
    assert by_id["util.ts::toTitle"].kind == "function"
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        ("page.ts::render", "util.ts::toTitle"),
    }


def test_expression_arrows_keep_calls_in_their_own_bodies(tmp_path: Path) -> None:
    (tmp_path / "arrows.js").write_text(
        "const label = () => /* label */ 'ready'\n"
        "const run = () =>\n"
        "  before()\n"
        "function outer() {\n"
        "  const load = async item => pack(\n"
        "    parse(item),\n"
        "  )\n"
        "  const make = () => ({ value: load('a') });\n"
        "  return after(make());\n"
        "}\n"
        "const accepts = item => /[)}]/.test(item) && parse(item)\n"
        "function before() { return 1; }\n"
        "function parse(value) { return value; }\n"
        "function pack(value) { return value; }\n"
        "function after(value) { return value; }\n",
        encoding="utf-8",
    )

    graph = scan_directory(tmp_path)
    by_id = {node.id: node for node in graph.nodes}
    assert by_id["arrows.js::label"].end_line == 1
    assert by_id["arrows.js::run"].end_line == 3
    assert by_id["arrows.js::outer.load"].end_line == 7
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        ("arrows.js::run", "arrows.js::before"),
        ("arrows.js::outer.load", "arrows.js::pack"),
        ("arrows.js::outer.load", "arrows.js::parse"),
        ("arrows.js::outer.make", "arrows.js::outer.load"),
        ("arrows.js::outer", "arrows.js::after"),
        ("arrows.js::outer", "arrows.js::outer.make"),
        ("arrows.js::accepts", "arrows.js::parse"),
    }


def test_typed_declaration_does_not_claim_a_following_arrow(tmp_path: Path) -> None:
    (tmp_path / "typed.ts").write_text(
        "let pending: string\n"
        "export const dispatch = () => resolve()\n"
        "function resolve() { return 'ready'; }\n",
        encoding="utf-8",
    )

    graph = scan_directory(tmp_path)
    assert {node.id for node in graph.nodes} == {"typed.ts::dispatch", "typed.ts::resolve"}
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        ("typed.ts::dispatch", "typed.ts::resolve"),
    }
