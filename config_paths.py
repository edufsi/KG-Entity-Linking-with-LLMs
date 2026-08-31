import os
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
CACHE_DIR = DATA_DIR / "cache"
RESULTS_DIR = ROOT_DIR / "resultados"


def _existing_or_first(paths):
    for path in paths:
        if path.exists():
            return path
    return paths[0]


def index_root():
    configured = os.environ.get("DBPEDIA_INDEX_ROOT")
    if configured:
        return Path(configured).expanduser()

    return _existing_or_first(
        [
            Path("/mnt/e/data/indexes"),
            Path("E:/data/indexes"),
            DATA_DIR / "indexes",
        ]
    )


def first_existing(*paths):
    return _existing_or_first([Path(path) for path in paths])
