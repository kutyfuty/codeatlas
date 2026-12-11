from pathlib import Path

from codeatlas.analyzers.c_family_analyzer import analyze_c_family
from codeatlas.scanner import scan_directory


def test_rust_type_path_and_inferred_local(tmp_path: Path) -> None:
    (tmp_path / "main.rs").write_text(
        """struct Decoy;
impl Decoy {
    fn new() -> Self { Decoy }
    fn go(&self) {}
}
struct S;
impl S {
    fn new() -> Self { S }
    fn go(&self) { helper(); }
}
fn helper() {}
fn main() { let x = S::new(); x.go(); }
""",
        encoding="utf-8",
    )
    edges = {(edge.source, edge.target) for edge in scan_directory(tmp_path).edges}
    assert edges == {
        ("main.rs::main", "main.rs::S.new"),
        ("main.rs::main", "main.rs::S.go"),
        ("main.rs::S.go", "main.rs::helper"),
    }


def test_rust_typed_local_and_same_named_function(tmp_path: Path) -> None:
    (tmp_path / "main.rs").write_text(
        """struct S;
impl S {
    fn go(&self) {}
}
fn go() {}
fn main() {
    let mut x: S = S;
    x.go();
    go();
}
""",
        encoding="utf-8",
    )
    edges = {(edge.source, edge.target) for edge in scan_directory(tmp_path).edges}
    assert edges == {
        ("main.rs::main", "main.rs::S.go"),
        ("main.rs::main", "main.rs::go"),
    }



def test_rust_chained_constructor_does_not_infer_the_constructor_owner() -> None:
    source = """struct Builder;
impl Builder {
    fn new() -> Self { Builder }
    fn finish(self) -> Value { Value }
    fn go(&self) {}
}
struct Value;
impl Value {
    fn go(&self) {}
}
fn main() { let x = Builder::new().finish(); x.go(); }
"""
    parsed = analyze_c_family(source, "main.rs", "rust")
    assert parsed.qualified_calls["main.rs::main"] == [("Builder", "new")]
    assert "go" in parsed.raw_calls["main.rs::main"]
