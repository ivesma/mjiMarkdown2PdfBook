"""Render Mermaid and PlantUML code blocks to images, with a content-addressed cache.

Mermaid uses the Mermaid CLI (``mmdc``, which drives Puppeteer/Chromium).
PlantUML can use any of:

* ``command``: a ``plantuml`` launcher on PATH
* ``jar``: ``java -jar plantuml.jar`` (``--plantuml-jar`` or ``PLANTUML_JAR``)
* ``docker``: ``docker run --rm -i plantuml/plantuml``
* ``server``: a PlantUML server URL. This sends diagram source over the
  network, so it is only used when configured explicitly.

Each rendered image is stored under ``<cache>/diagrams/<kind>-<sha256>.<ext>``.
The hash covers the diagram source and every rendering option, so an
unchanged diagram is never rendered twice.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shlex
import shutil
import subprocess
import tempfile
import urllib.request
import zlib
from dataclasses import dataclass
from pathlib import Path

from mdbookpdf.config import DiagramOptions
from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.images import image_size

log = logging.getLogger("mdbookpdf.diagrams")

DIAGRAM_LANGUAGES = {
    "mermaid": "mermaid",
    "mmd": "mermaid",
    "plantuml": "plantuml",
    "puml": "plantuml",
    "uml": "plantuml",
}


class DiagramError(Exception):
    """The renderer ran but failed on this diagram."""


class ToolUnavailable(DiagramError):
    """The rendering tool is not installed or not configured."""


@dataclass(frozen=True)
class DiagramImage:
    path: Path
    kind: str
    display_width_px: float | None = None

    @property
    def uri(self) -> str:
        return self.path.resolve().as_uri()


def split_command(command: str) -> list[str]:
    parts = shlex.split(command, posix=(os.name != "nt"))
    return [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def _which(parts: list[str]) -> list[str] | None:
    if not parts:
        return None
    exe = shutil.which(parts[0])
    if exe is None and Path(parts[0]).is_file():
        exe = parts[0]
    return [exe, *parts[1:]] if exe else None


def _run(cmd: list[str], *, input_bytes: bytes | None = None, timeout: int) -> subprocess.CompletedProcess:
    log.debug("Running %s", " ".join(cmd))
    try:
        return subprocess.run(cmd, input=input_bytes, capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise ToolUnavailable(f"cannot execute {cmd[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DiagramError(f"{Path(cmd[0]).name} timed out after {timeout}s") from exc


def _stderr(proc: subprocess.CompletedProcess) -> str:
    text = (proc.stderr or b"").decode("utf-8", "replace").strip() or \
        (proc.stdout or b"")[:2000].decode("utf-8", "replace").strip()
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-8:]) or f"exit code {proc.returncode}"


class DiagramCache:
    def __init__(self, cache_dir: Path, enabled: bool = True) -> None:
        self.dir = cache_dir / "diagrams"
        self.enabled = enabled

    def path_for(self, kind: str, source: str, ext: str, signature: str) -> Path:
        digest = hashlib.sha256(f"{kind}\0{ext}\0{signature}\0{source}".encode()).hexdigest()
        return self.dir / f"{kind}-{digest[:32]}.{ext}"

    def get(self, path: Path) -> Path | None:
        if self.enabled and path.is_file() and path.stat().st_size > 0:
            return path
        return None

    def put(self, path: Path, data: bytes) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return path


class MermaidRenderer:
    kind = "mermaid"
    install_hint = "install Node.js and run 'npm install -g @mermaid-js/mermaid-cli', or set --mermaid-cmd"

    def __init__(self, options: DiagramOptions, cache: DiagramCache) -> None:
        self.options = options
        self.cache = cache
        self.fmt = (options.mermaid_format or "png").lower()
        if self.fmt not in ("png", "svg", "pdf"):
            self.fmt = "png"
        if self.fmt == "pdf":  # mmdc can do PDF but engines expect images
            self.fmt = "png"

    def command(self) -> list[str] | None:
        configured = self.options.mermaid_command or os.environ.get("MDBOOKPDF_MERMAID_CMD")
        return _which(split_command(configured)) if configured else _which(["mmdc"])

    def _signature(self) -> str:
        o = self.options
        config_text = ""
        for p in (o.mermaid_config, o.puppeteer_config):
            if p and Path(p).is_file():
                config_text += Path(p).read_text(encoding="utf-8", errors="replace")
        return f"{o.mermaid_theme}|{o.mermaid_scale}|{o.mermaid_background}|{config_text}"

    def render(self, source: str) -> DiagramImage:
        target = self.cache.path_for(self.kind, source, self.fmt, self._signature())
        cached = self.cache.get(target)
        if cached is None:
            cmd = self.command()
            if cmd is None:
                raise ToolUnavailable(f"Mermaid CLI (mmdc) not found: {self.install_hint}")
            with tempfile.TemporaryDirectory(prefix="mdbookpdf-mmd-") as tmp:
                tmp_dir = Path(tmp)
                in_file, out_file = tmp_dir / "diagram.mmd", tmp_dir / f"diagram.{self.fmt}"
                in_file.write_text(source, encoding="utf-8")
                args = [*cmd, "-i", str(in_file), "-o", str(out_file),
                        "-b", self.options.mermaid_background, "-t", self.options.mermaid_theme]
                if self.fmt == "png":
                    args += ["-s", str(self.options.mermaid_scale)]
                config = self.options.mermaid_config
                if not config and self.fmt == "svg":
                    # WeasyPrint cannot draw <foreignObject>; ask Mermaid for plain SVG text labels.
                    config_path = tmp_dir / "mermaid-config.json"
                    config_path.write_text(json.dumps({"htmlLabels": False, "flowchart": {"htmlLabels": False}}),
                                           encoding="utf-8")
                    config = str(config_path)
                if config:
                    args += ["-c", config]
                puppeteer = self.options.puppeteer_config or os.environ.get("MDBOOKPDF_PUPPETEER_CONFIG")
                if puppeteer:
                    args += ["-p", puppeteer]
                proc = _run(args, timeout=self.options.timeout)
                if proc.returncode != 0 or not out_file.is_file():
                    raise DiagramError(f"mmdc failed: {_stderr(proc)}")
                cached = self.cache.put(target, out_file.read_bytes())
        width = None
        if self.fmt == "png":
            size = image_size(cached)
            if size:
                width = size[0] / max(1, int(self.options.mermaid_scale))
        return DiagramImage(cached, self.kind, width)


class PlantUmlRenderer:
    kind = "plantuml"
    install_hint = ("install PlantUML ('plantuml' on PATH), set --plantuml-jar / PLANTUML_JAR with Java "
                    "installed, or use --plantuml-mode docker")

    def __init__(self, options: DiagramOptions, cache: DiagramCache) -> None:
        self.options = options
        self.cache = cache
        self.fmt = (options.plantuml_format or "svg").lower()
        if self.fmt not in ("png", "svg"):
            self.fmt = "svg"

    def _command_mode(self) -> list[str] | None:
        configured = self.options.plantuml_command or os.environ.get("MDBOOKPDF_PLANTUML_CMD")
        return _which(split_command(configured)) if configured else _which(["plantuml"])

    def _jar_mode(self) -> list[str] | None:
        jar = self.options.plantuml_jar or os.environ.get("PLANTUML_JAR")
        if not jar or not Path(jar).is_file():
            return None
        java = shutil.which("java")
        java_home = os.environ.get("JAVA_HOME")
        if java is None and java_home:
            candidate = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
            java = str(candidate) if candidate.is_file() else None
        if java is None:
            return None
        return [java, "-Djava.awt.headless=true", "-jar", str(Path(jar).resolve())]

    def _docker_mode(self) -> list[str] | None:
        docker = shutil.which("docker")
        if docker is None:
            return None
        return [docker, "run", "--rm", "-i", self.options.plantuml_docker_image]

    def resolve_mode(self) -> tuple[str, list[str] | None]:
        mode = (self.options.plantuml_mode or "auto").lower()
        if mode == "server" or (mode == "auto" and self.options.plantuml_server):
            return "server", None
        if mode == "command":
            return mode, self._command_mode()
        if mode == "jar":
            return mode, self._jar_mode()
        if mode == "docker":
            return mode, self._docker_mode()
        for name, finder in (("command", self._command_mode), ("jar", self._jar_mode)):
            cmd = finder()
            if cmd:
                return name, cmd
        return "auto", None

    @staticmethod
    def normalise_source(source: str) -> str:
        stripped = source.strip()
        if not stripped.startswith("@start"):
            stripped = f"@startuml\n{stripped}\n@enduml"
        return stripped + "\n"

    def render(self, source: str) -> DiagramImage:
        source = self.normalise_source(source)
        target = self.cache.path_for(self.kind, source, self.fmt, "")
        cached = self.cache.get(target)
        if cached is None:
            mode, cmd = self.resolve_mode()
            if mode == "server":
                data = self._render_server(source)
            else:
                if cmd is None:
                    raise ToolUnavailable(f"PlantUML not available ({mode} mode): {self.install_hint}")
                proc = _run([*cmd, "-pipe", f"-t{self.fmt}", "-charset", "UTF-8"],
                            input_bytes=source.encode("utf-8"), timeout=self.options.timeout)
                if proc.returncode != 0 or not proc.stdout:
                    raise DiagramError(f"PlantUML failed: {_stderr(proc)}")
                data = proc.stdout
            cached = self.cache.put(target, data)
        return DiagramImage(cached, self.kind, None)

    def _render_server(self, source: str) -> bytes:
        server = (self.options.plantuml_server or "").rstrip("/")
        if not server:
            raise ToolUnavailable("PlantUML server mode requires --plantuml-server URL")
        url = f"{server}/{self.fmt}/{plantuml_encode(source)}"
        request = urllib.request.Request(url, headers={"User-Agent": "mdbookpdf"})
        try:
            with urllib.request.urlopen(request, timeout=self.options.timeout) as response:  # noqa: S310
                return response.read()
        except OSError as exc:
            raise DiagramError(f"PlantUML server request failed: {exc}") from exc


_STD_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_PUML_B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
_B64_TRANSLATE = str.maketrans(_STD_B64, _PUML_B64)


def plantuml_encode(source: str) -> str:
    """Encode diagram text the way PlantUML servers expect (raw deflate + PlantUML base64)."""
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    data = compressor.compress(source.encode("utf-8")) + compressor.flush()
    if len(data) % 3:
        data += b"\0" * (3 - len(data) % 3)
    return base64.b64encode(data).decode("ascii").translate(_B64_TRANSLATE)


class DiagramService:
    """What the Markdown renderer calls to turn a fenced block into an image."""

    def __init__(self, options: DiagramOptions, cache_dir: Path, diagnostics: Diagnostics,
                 use_cache: bool = True) -> None:
        self.options = options
        self.diagnostics = diagnostics
        cache = DiagramCache(cache_dir, enabled=use_cache)
        self.renderers = {"mermaid": MermaidRenderer(options, cache), "plantuml": PlantUmlRenderer(options, cache)}
        self.rendered = 0
        self.failed = 0

    @staticmethod
    def kind_for(lang: str) -> str | None:
        return DIAGRAM_LANGUAGES.get((lang or "").strip().lower())

    def render(self, lang: str, source: str, origin: str) -> DiagramImage | None:
        kind = self.kind_for(lang)
        if kind is None or not self.options.enabled:
            return None
        try:
            image = self.renderers[kind].render(source)
        except ToolUnavailable as exc:
            self.failed += 1
            self.diagnostics.warn(f"{kind}-unavailable", str(exc))
            return None
        except DiagramError as exc:
            self.failed += 1
            self.diagnostics.warn(f"{kind}-error", str(exc), origin)
            return None
        self.rendered += 1
        return image
