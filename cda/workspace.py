"""Workspaces: one folder per discovery context, each with its own tree.

  data/workspaces/<slug>/
    workspace.json   name, kind (scenario | document | url), mode (autonomous | coach),
                     drill, url, brief, created_at
    tree.json        the Opportunity Solution Tree (each workspace has its own)
    scenario/        public.json + hidden.json      (practice scenarios)
    transcripts/     interview transcripts           (scenario)
    docs/            uploaded case, as markdown       (document)
    app/             the vibecoded app                (autonomous scenario, document)
    interviews/      the learner's live interviews    (coach)
    coach.json       coaching conversations per step  (coach)
    pipeline.json    the autonomous run's state       (autonomous)
    reports/         Steward and Analyzer reports
    archive/         trees archived by Start over
    builder.json     the Builder chat log

Two modes share the same tree model and rules:
  autonomous  Agent 1: the AI runs discovery, the PM watches and decides at the gates
  coach       Agent 2: the learner does the discovery, the AI coaches
"""

import json
import re
import shutil
from datetime import datetime
from io import BytesIO
from pathlib import Path

from cda import scenario
from cda.tree import Tree, TreeError

DATA = Path("data")
ROOT = DATA / "workspaces"
ACTIVE = ROOT / "active.txt"
STARTER = Path(__file__).parent / "starter"
KINDS = ("scenario", "document", "url")
MODES = ("autonomous", "coach")
MAX_UPLOAD = 15 * 1024 * 1024


class Workspace:
    def __init__(self, slug: str):
        self.slug = slug
        self.root = ROOT / slug
        if not (self.root / "workspace.json").exists():
            raise TreeError(f"no workspace '{slug}'")
        self.meta = json.loads((self.root / "workspace.json").read_text(encoding="utf-8"))
        self._upgrade()

    def _upgrade(self) -> None:
        """Practice workspaces made before scenarios existed get the starter scenario,
        and the two starter interviews added later. Additive only: nothing is replaced."""
        if self.kind != "scenario" or self.brief or self.scenario_dir.exists():
            return
        scenario.save(self.scenario_dir, scenario.starter())
        if self.mode == "autonomous" and self.transcripts.exists():
            for t in (STARTER / "transcripts").glob("*.md"):
                if not (self.transcripts / t.name).exists():
                    shutil.copy(t, self.transcripts / t.name)

    name = property(lambda self: self.meta["name"])
    kind = property(lambda self: self.meta["kind"])
    mode = property(lambda self: self.meta.get("mode", "autonomous"))
    drill = property(lambda self: self.meta.get("drill", ""))
    brief = property(lambda self: self.meta.get("brief", ""))
    # Autopilot: the AI also decides at the gates (autonomous mode only). On unless turned off.
    autopilot = property(lambda self: self.mode == "autonomous" and self.meta.get("autopilot", True))

    def set_autopilot(self, on: bool) -> None:
        self.meta["autopilot"] = bool(on)
        (self.root / "workspace.json").write_text(json.dumps(self.meta, indent=2), encoding="utf-8")
    url = property(lambda self: self.meta.get("url", ""))
    tree_path = property(lambda self: self.root / "tree.json")
    transcripts = property(lambda self: self.root / "transcripts")
    docs = property(lambda self: self.root / "docs")
    app = property(lambda self: self.root / "app")
    reports = property(lambda self: self.root / "reports")
    archive = property(lambda self: self.root / "archive")
    builder_log = property(lambda self: self.root / "builder.json")
    scenario_dir = property(lambda self: self.root / "scenario")
    interviews = property(lambda self: self.root / "interviews")
    coach_file = property(lambda self: self.root / "coach.json")
    pipeline_file = property(lambda self: self.root / "pipeline.json")

    def public(self):
        return scenario.load_public(self.scenario_dir)

    def hidden(self):
        """The scenario's hidden half. Callers decide who may see it; the Autonomous agent never does."""
        return scenario.load_hidden(self.scenario_dir)

    def tree(self) -> Tree:
        return Tree(self.tree_path)

    def sources(self) -> list[str]:
        """Files the Synthesizer can read: transcripts, or the uploaded document."""
        folder = self.docs if self.kind == "document" else self.transcripts
        return sorted(p.name for p in folder.glob("*.md")) if folder.exists() else []

    def source_path(self, name: str) -> Path:
        if name not in self.sources():
            raise TreeError(f"unknown source '{name}'")
        return (self.docs if self.kind == "document" else self.transcripts) / name

    def document_text(self) -> str:
        return "\n\n".join(p.read_text(encoding="utf-8") for p in sorted(self.docs.glob("*.md")))

    def latest_report(self, prefix: str) -> str:
        reports = sorted(self.reports.glob(f"{prefix}-*.md"),
                         key=lambda p: p.stat().st_mtime) if self.reports.exists() else []
        return reports[-1].read_text(encoding="utf-8") if reports else ""

    def summary(self) -> dict:
        pub = self.public()
        return {"slug": self.slug, "name": self.name, "kind": self.kind, "url": self.url,
                "mode": self.mode, "drill": self.drill, "brief": self.brief, "autopilot": self.autopilot,
                "scenario": pub.product_name if pub else ""}


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    return slug or "workspace"


def list_all() -> list[Workspace]:
    ensure_default()
    return [Workspace(p.name) for p in sorted(ROOT.iterdir()) if (p / "workspace.json").exists()]


def active() -> Workspace:
    ensure_default()
    slug = ACTIVE.read_text(encoding="utf-8").strip() if ACTIVE.exists() else ""
    try:
        return Workspace(slug)
    except TreeError:
        first = list_all()[0]
        set_active(first.slug)
        return first


def delete(slug: str) -> str:
    """Remove a case from the app. Its folder moves to data/trash/ (not shared, not in git),
    so a mistaken delete can still be recovered by hand."""
    ws = Workspace(slug)
    was_active = ACTIVE.exists() and ACTIVE.read_text(encoding="utf-8").strip() == slug
    trash = DATA / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    target = trash / f"{slug}-{datetime.now():%Y%m%d-%H%M%S}"
    shutil.move(str(ws.root), target)
    if was_active:
        rest = [p.name for p in sorted(ROOT.iterdir()) if (p / "workspace.json").exists()]
        if rest:
            set_active(rest[0])
        else:
            ACTIVE.unlink(missing_ok=True)      # the next request creates the starter case again
    return f"deleted '{ws.name}' (moved to {target.as_posix()})"


def set_active(slug: str) -> Workspace:
    ws = Workspace(slug)
    ACTIVE.write_text(slug, encoding="utf-8")
    return ws


def pdf_to_markdown(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(data))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n\n".join(f"<!-- page {i} -->\n{t}" for i, t in enumerate(pages, 1) if t)
    if not text.strip():
        raise TreeError("no text found in this PDF (is it a scan?); upload a text PDF or markdown")
    return text


def create(name: str, kind: str, url: str = "", filename: str = "", data: bytes = b"",
           mode: str = "autonomous", drill: str = "", generate: bool = False, brief: str = "") -> Workspace:
    """generate=True: a new fictional product is generated from `brief` afterwards (an agent
    run started by the caller). Otherwise practice scenarios use the starter job tracker."""
    from cda import drills
    if kind not in KINDS:
        raise TreeError(f"kind must be one of {KINDS}")
    if mode not in MODES:
        raise TreeError(f"mode must be one of {MODES}")
    if drill:
        if drill not in drills.DRILLS:
            raise TreeError(f"unknown drill '{drill}'")
        if mode != "coach":
            raise TreeError("drills are part of the Practice Coach")
        kind, generate = "scenario", False
    if generate and kind != "scenario":
        raise TreeError("only practice scenarios can be generated")
    if generate and len(brief.strip()) < 10:
        raise TreeError("describe the practice product to generate (10+ characters)")
    if not name.strip():
        raise TreeError("give the workspace a name")
    if kind == "url" and not re.match(r"^https?://", url):
        raise TreeError("give a full URL starting with http:// or https://")
    if kind == "document":
        if not data:
            raise TreeError("upload a PDF or markdown file")
        if len(data) > MAX_UPLOAD:
            raise TreeError("file is larger than 15 MB")
        if not filename.lower().endswith((".pdf", ".md", ".markdown", ".txt")):
            raise TreeError("only .pdf, .md or .txt files")

    ROOT.mkdir(parents=True, exist_ok=True)
    slug, n = slugify(name), 2
    while (ROOT / slug).exists():
        slug, n = f"{slugify(name)}-{n}", n + 1
    root = ROOT / slug
    root.mkdir()
    for sub in ("reports", "archive"):
        (root / sub).mkdir()

    if kind == "scenario":
        if not generate:
            scenario.save(root / "scenario", scenario.starter())
        # The Autonomous agent reads ready-made synthetic interviews; the learner
        # interviews the simulated customers personally (drills may seed transcripts).
        if mode == "autonomous" and not generate:
            shutil.copytree(STARTER / "transcripts", root / "transcripts")
        else:
            (root / "transcripts").mkdir()
        if mode == "autonomous":
            shutil.copytree(STARTER / "job-tracker", root / "app")
    elif kind == "document":
        (root / "docs" / "original").mkdir(parents=True)
        (root / "docs" / "original" / Path(filename).name).write_bytes(data)
        text = pdf_to_markdown(data) if filename.lower().endswith(".pdf") else data.decode("utf-8", "replace")
        (root / "docs" / f"{slugify(Path(filename).stem)}.md").write_text(text, encoding="utf-8")
        if mode == "autonomous":
            shutil.copytree(STARTER / "empty-app", root / "app")

    meta = {"name": name.strip(), "kind": kind, "mode": mode, "drill": drill, "url": url,
            "brief": brief.strip() if generate else "",
            "created_at": datetime.now().isoformat(timespec="seconds")}
    (root / "workspace.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    ws = set_active(slug)
    if drill:
        drills.seed(ws, drill)
    return ws


def ensure_default() -> None:
    """First run: turn the old single-tree layout into a 'job-tracker' workspace."""
    if ROOT.exists() and any((p / "workspace.json").exists() for p in ROOT.iterdir() if p.is_dir()):
        return
    ws = create("Job tracker (practice)", "scenario")
    old_tree, old_archive, old_reports = DATA / "trees" / "job-tracker.json", DATA / "trees" / "archive", DATA / "reports"
    if old_tree.exists():
        shutil.move(str(old_tree), ws.tree_path)
    if old_archive.exists():
        for item in old_archive.iterdir():
            shutil.move(str(item), ws.archive / item.name)
    if old_reports.exists():
        for item in old_reports.glob("*.md"):
            shutil.move(str(item), ws.reports / item.name)
