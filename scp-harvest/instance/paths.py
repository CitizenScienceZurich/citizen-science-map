"""Where an installation keeps what it produces: never in the code folders, never in git, never sent by a deployment.

Data folder: SCP_DATA, else data/<id>/ next to the code. The institution: SCP_INSTANCE, else the file .instance next to
the code (written on a server by the deployment, so that cron and manual commands need no setting).

    data/<id>/  *.json               cards, publications, media, corrections, decisions
                snapshots/           SNSF and CORDIS extracts
                web/data/            last build (publier.py copies it to the served folder)
                logs/  backups/      journals, locks, archives
"""
from __future__ import annotations

import os
from pathlib import Path

from .config import REPO, ConfigError, find

# what a new installation starts with; `init` writes a file only if it is missing
EMPTY = {
    "cartographie_donnees.json": {"meta": {}, "entities": []},
    "cs_corpus_publications.json": {"n": 0, "publications": []},
    "cs_media_evenements.json": {"n": 0, "items": []},
    "cs_allsources_ecartes.json": {"n": 0, "items": []},
    "statuts_projets.json": {"projets": {}},
    "poles_publications.json": {"publications": {}},
    "retours_scp_overrides.json": None,               # defaults/corrections.json: its format is described inside
}


def data_dir() -> Path:
    value = os.environ.get("SCP_DATA", "").strip()
    path = Path(value).expanduser() if value else REPO / "data" / find().resolve().name
    if path.resolve().is_relative_to((REPO / "scp").resolve()):
        raise ConfigError([f"SCP_DATA: {path} is inside the served folder; everything in it would be public"])
    return path


def init() -> list[str]:
    """Creates the data folder and the missing files; → names of the files created."""
    import json
    folder, created = data_dir(), []
    for sub in ("logs", "backups", "snapshots", "web/data"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    for name, content in EMPTY.items():
        p = folder / name
        if p.exists():
            continue
        text = ((REPO / "defaults" / "corrections.json").read_text("utf-8") if content is None
                else json.dumps(content, ensure_ascii=False, indent=1) + "\n")
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(text, "utf-8")
        os.replace(tmp, p)
        created.append(name)
    return created


DATA = data_dir()
