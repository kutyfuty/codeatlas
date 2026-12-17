from pathlib import Path

from codeatlas.scanner import scan_directory


def test_ruby_class_method_and_relative_call(tmp_path: Path) -> None:
    (tmp_path / "formatter.rb").write_text(
        "class Formatter\n  def self.render(value)\n    value\n  end\nend\n",
        encoding="utf-8",
    )
    (tmp_path / "app.rb").write_text(
        "require_relative 'formatter'\n"
        "def run(value)\n  Formatter.render(value)\n  Formatter.render\nend\n",
        encoding="utf-8",
    )

    graph = scan_directory(tmp_path)
    assert {(f.path, f.language) for f in graph.files} == {
        ("app.rb", "ruby"), ("formatter.rb", "ruby"),
    }
    nodes = {node.id: node for node in graph.nodes}
    assert nodes["formatter.rb::Formatter"].kind == "class"
    method = nodes["formatter.rb::Formatter.render"]
    assert (method.kind, method.parent, method.start_line, method.end_line) == (
        "method", "Formatter", 2, 4,
    )
    assert [(edge.source, edge.target) for edge in graph.edges] == [
        ("app.rb::run", "formatter.rb::Formatter.render"),
    ]
    assert graph.edges[0].call_count == 1
