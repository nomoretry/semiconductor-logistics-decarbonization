"""Render only the current-dispatch question with the registered substituted inputs."""
from __future__ import annotations

import hashlib
from pathlib import Path

from ..ablation import split_by_sku, substitute
from ..graph import compact, state_text
from .data import LlmError, Record, canonical, digest
from .rules import RULES
from .rules_v3 import CAPACITY_LABEL, CARBON_LABEL, SKU_RULES
from .statement import prompt_file, scenario_line, write_gzip

ARMS = ("I1", "I3", "I5")


def statement(graph: Record, arm: str) -> str:
    obs = graph["observation"]
    rules = RULES
    if arm == "I5":
        rules = SKU_RULES
        parts = split_by_sku(obs)
        extra = [f"{CAPACITY_LABEL} = {compact([p['public']['capacity'] for p in parts])}",
                 f"{CARBON_LABEL} = {compact([p['carbon_remaining'] for p in parts])}"]
        lines = graph["state_text"]["en"].splitlines()
        index = next(i for i, line in enumerate(lines) if " (carbon_remaining) = " in line)
        lines[index + 1:index + 1] = extra
        state = "\n".join(lines)
    elif arm in ("I1", "I3"):
        obs = substitute(obs, arm)
        state = state_text(obs)["en"]
    else:
        raise LlmError(f"Unknown v3 intervention {arm}")
    question = next(node["question"]["en"] for node in graph["nodes"] if node["id"] == "B")
    return "\n\n".join([rules, state, scenario_line(obs), question])


def payload(graphs: list[Record], arm: str) -> bytes:
    lines = []
    for graph in graphs:
        text = statement(graph, arm)
        lines.append(canonical({"id": graph["id"], "stage": "B", "node_id": "B", "mode": arm, "lang": "en",
                                "source": "gold", "prompt": text, "characters": len(text)}) + b"\n")
    return b"".join(lines)


def export(graphs: list[Record], directory: Path) -> Record:
    directory.mkdir(parents=True, exist_ok=False)
    files, content = {}, {}
    for arm in ARMS:
        data = payload(graphs, arm)
        name = prompt_file(arm)
        write_gzip(directory / name, data)
        files[name] = digest(directory / name)
        content[name] = hashlib.sha256(data).hexdigest()
    manifest = {"algorithm": "SHA256", "files": files, "content": content,
                "prompts": dict.fromkeys(ARMS, len(graphs))}
    (directory / "manifest.json").write_bytes(canonical(manifest) + b"\n")
    return manifest
