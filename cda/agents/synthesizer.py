"""Research Agent, part 1: turns one transcript or document into Evidence nodes."""

from pathlib import Path

from cda.agents.runner import run_agent
from cda.tools import evidence_tools
from cda.tree import Tree


async def run(tree: Tree, source_path: str | Path, mode: str = "interview") -> None:
    """mode 'interview' for transcripts, 'document' for an uploaded product case."""
    path = Path(source_path)
    text = path.read_text(encoding="utf-8")
    refusals: list[dict] = []
    # source_ref = the file inside the workspace, e.g. "transcripts/01.md"
    ref = f"{path.parent.name}/{path.name}"
    tools = evidence_tools(tree, text, path.stem, ref, refusals, mode=mode)
    if mode == "document":
        task = f"Extract evidence from this product document:\n\n{text}"
        await run_agent("document_synthesizer", task, tree, tools, refusals,
                        stage="evidence", inputs=[ref])
    else:
        task = f"Synthesize this interview transcript:\n\n{text}"
        await run_agent("interview_synthesizer", task, tree, tools, refusals,
                        stage="evidence", inputs=[ref])
