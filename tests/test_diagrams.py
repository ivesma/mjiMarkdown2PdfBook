import subprocess
import zlib
from pathlib import Path

from PIL import Image

from mdbookpdf import diagrams
from mdbookpdf.config import DiagramOptions
from mdbookpdf.diagrams import (
    DiagramCache,
    DiagramService,
    MermaidRenderer,
    PlantUmlRenderer,
    plantuml_encode,
)


class Recorder:
    """Stands in for subprocess.run: records calls and writes fake outputs."""

    def __init__(self, returncode=0, stdout=b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
        self.calls = []
        self.returncode = returncode
        self.stdout = stdout

    def __call__(self, cmd, input=None, capture_output=True, timeout=None, check=False):  # noqa: A002
        self.calls.append((cmd, input))
        if "-o" in cmd and self.returncode == 0:
            out = Path(cmd[cmd.index("-o") + 1])
            if out.suffix == ".png":
                Image.new("RGB", (400, 200), "white").save(out)
            else:
                out.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, b"boom: syntax error")


def test_mermaid_render_and_cache(tmp_path, monkeypatch, diagnostics):
    rec = Recorder()
    monkeypatch.setattr(diagrams.subprocess, "run", rec)
    monkeypatch.setattr(diagrams, "_which", lambda parts: ["/usr/bin/mmdc", *parts[1:]])
    service = DiagramService(DiagramOptions(), tmp_path, diagnostics)
    first = service.render("mermaid", "graph TD; A-->B", "a.md")
    second = service.render("mermaid", "graph TD; A-->B", "b.md")
    assert first.path == second.path and first.path.suffix == ".png"
    assert first.display_width_px == 200  # 400px rendered at scale 2
    assert len(rec.calls) == 1  # second call came from the cache
    cmd = rec.calls[0][0]
    assert cmd[0] == "/usr/bin/mmdc" and "-s" in cmd and "-b" in cmd and "-t" in cmd
    assert diagnostics.count == 0


def test_mermaid_svg_gets_plain_label_config(tmp_path, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(diagrams.subprocess, "run", rec)
    monkeypatch.setattr(diagrams, "_which", lambda parts: ["mmdc"])
    r = MermaidRenderer(DiagramOptions(mermaid_format="svg", puppeteer_config="/etc/p.json"), DiagramCache(tmp_path))
    img = r.render("graph LR; X-->Y")
    cmd = rec.calls[0][0]
    assert img.path.suffix == ".svg" and "-c" in cmd and cmd[cmd.index("-p") + 1] == "/etc/p.json"


def test_cache_disabled_rerenders(tmp_path, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(diagrams.subprocess, "run", rec)
    monkeypatch.setattr(diagrams, "_which", lambda parts: ["mmdc"])
    r = MermaidRenderer(DiagramOptions(), DiagramCache(tmp_path, enabled=False))
    r.render("graph TD; A")
    r.render("graph TD; A")
    assert len(rec.calls) == 2


def test_mermaid_missing_tool_warns_once(tmp_path, monkeypatch, diagnostics):
    monkeypatch.setattr(diagrams, "_which", lambda parts: None)
    service = DiagramService(DiagramOptions(), tmp_path, diagnostics)
    assert service.render("mermaid", "graph TD; A", "a.md") is None
    assert service.render("mermaid", "graph TD; B", "b.md") is None
    assert [p.code for p in diagnostics.problems] == ["mermaid-unavailable"]


def test_mermaid_failure_reports_stderr(tmp_path, monkeypatch, diagnostics):
    monkeypatch.setattr(diagrams.subprocess, "run", Recorder(returncode=1))
    monkeypatch.setattr(diagrams, "_which", lambda parts: ["mmdc"])
    service = DiagramService(DiagramOptions(), tmp_path, diagnostics)
    assert service.render("mermaid", "graph ???", "a.md") is None
    assert diagnostics.problems[0].code == "mermaid-error" and "syntax error" in diagnostics.problems[0].message


def test_plantuml_pipe_mode_wraps_source(tmp_path, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(diagrams.subprocess, "run", rec)
    monkeypatch.setattr(PlantUmlRenderer, "_command_mode", lambda self: ["plantuml"])
    img = PlantUmlRenderer(DiagramOptions(), DiagramCache(tmp_path)).render("A -> B : hi")
    cmd, stdin = rec.calls[0]
    assert cmd == ["plantuml", "-pipe", "-tsvg", "-charset", "UTF-8"]
    assert stdin.decode().startswith("@startuml\nA -> B : hi\n@enduml")
    assert img.path.read_bytes().startswith(b"<svg")


def test_plantuml_mode_resolution(tmp_path, monkeypatch):
    jar = tmp_path / "plantuml.jar"
    jar.write_bytes(b"jar")
    monkeypatch.setattr(diagrams.shutil, "which", lambda name: f"/usr/bin/{name}" if name in ("java", "docker") else None)
    monkeypatch.setattr(diagrams, "_which", lambda parts: None)
    r = PlantUmlRenderer(DiagramOptions(plantuml_jar=str(jar)), DiagramCache(tmp_path))
    mode, cmd = r.resolve_mode()
    assert mode == "jar" and cmd[0] == "/usr/bin/java" and cmd[-1] == str(jar.resolve())
    docker = PlantUmlRenderer(DiagramOptions(plantuml_mode="docker"), DiagramCache(tmp_path)).resolve_mode()
    assert docker[1][:4] == ["/usr/bin/docker", "run", "--rm", "-i"]
    server = PlantUmlRenderer(DiagramOptions(plantuml_server="https://puml.example"), DiagramCache(tmp_path))
    assert server.resolve_mode() == ("server", None)


def test_plantuml_encoding_round_trips():
    source = "@startuml\nAlice -> Bob: héllo 日本\n@enduml"
    encoded = plantuml_encode(source)
    std = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    puml = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
    import base64
    raw = base64.b64decode(encoded.translate(str.maketrans(puml, std)))
    assert zlib.decompressobj(-15).decompress(raw).decode("utf-8") == source


def test_kind_detection_and_disabled(tmp_path, diagnostics):
    assert DiagramService.kind_for("PUML") == "plantuml"
    assert DiagramService.kind_for("python") is None
    service = DiagramService(DiagramOptions(enabled=False), tmp_path, diagnostics)
    assert service.render("mermaid", "graph TD; A", "x") is None and diagnostics.count == 0


def test_split_command_handles_quotes():
    assert diagrams.split_command('npx -y "@mermaid-js/mermaid-cli"') == ["npx", "-y", "@mermaid-js/mermaid-cli"]
