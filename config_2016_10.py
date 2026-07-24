from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
CACHE_DIR = DATA_DIR / "cache"
INDEX_DIR = DATA_DIR / "indexes"
RESULTS_DIR = ROOT_DIR / "resultados"

DEFAULT_LLM_MODEL = "gemma3:12b"
OLLAMA_URL = "http://localhost:11434/api/generate"
BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"

DEFAULT_ENTITY_JSON = INDEX_DIR / "2016-10/dbpedia_2016_10_hdt_entities.json"
DEFAULT_MAPPING_PATH = INDEX_DIR / "2016-10/dbpedia_2016_10_hdt_mapping.json"
DEFAULT_FAISS_PATH = INDEX_DIR / "2016-10/dbpedia_2016_10_hdt_entities_index.faiss"
DEFAULT_BM25_PATH = INDEX_DIR / "2016-10/dbpedia_2016_10_hdt_entities_index.bm25"
DEFAULT_LUCENE_INDEX_PATH = INDEX_DIR / "2016-10/lucene_entidades"