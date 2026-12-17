from pathlib import Path

from codeatlas.scanner import scan_directory


SETTER = """\
class Settings
  def format=(value)
    @format = value
  end
  def run
    self.format()
    self.keep()
  end
  def keep() = 1
end
"""

SINGLETON = """\
class Formatter
end

def Formatter.render(value)
  value
end

def run(value)
  Formatter.render(value)
end
"""

PERCENT_LITERAL = r"""\
module Formatter
  def self.run
    template = %q{ { self.fake() } # text }
    pattern = %r!self.fake\(\)!
    self.keep()
  end
  def self.fake(); end
  def self.keep(); end
end
"""


def scan_ruby(root: Path, source: str):
    (root / "example.rb").write_text(source, encoding="utf-8")
    return scan_directory(root)


def test_setter_does_not_create_a_getter(tmp_path: Path) -> None:
    graph = scan_ruby(tmp_path, SETTER)
    assert {node.id for node in graph.nodes} == {
        "example.rb::Settings",
        "example.rb::Settings#format=",
        "example.rb::Settings#run",
        "example.rb::Settings#keep",
    }
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        ("example.rb::Settings#run", "example.rb::Settings#keep"),
    }


def test_explicit_singleton_method_uses_the_named_receiver(tmp_path: Path) -> None:
    graph = scan_ruby(tmp_path, SINGLETON)
    assert {node.id for node in graph.nodes} == {
        "example.rb::Formatter", "example.rb::Formatter.render", "example.rb::run",
    }
    assert [(edge.source, edge.target) for edge in graph.edges] == [
        ("example.rb::run", "example.rb::Formatter.render"),
    ]


def test_percent_literal_contents_do_not_create_call_edges(tmp_path: Path) -> None:
    graph = scan_ruby(tmp_path, PERCENT_LITERAL.removeprefix("\\\n"))
    assert "example.rb::Formatter.fake" in {node.id for node in graph.nodes}
    assert [(edge.source, edge.target) for edge in graph.edges] == [
        ("example.rb::Formatter.run", "example.rb::Formatter.keep"),
    ]
