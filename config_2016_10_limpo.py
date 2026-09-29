from config_paths import CACHE_DIR, DATA_DIR, RAW_DATA_DIR, RESULTS_DIR, ROOT_DIR, first_existing, index_root


INDEX_DIR = index_root()
VERSION_INDEX_DIR = INDEX_DIR / "2016-10"

DEFAULT_LLM_MODEL = "gemma3:12b"
OLLAMA_URL = "http://localhost:11434/api/generate"
BGE_MODEL_NAME = "BAAI/bge-base-en-v1.5"

DEFAULT_ENTITY_JSON = VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities.json"
DEFAULT_MAPPING_PATH = first_existing(
    VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_mapping.json",
    VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities_mapping.json",
)
DEFAULT_FAISS_PATH = first_existing(
    VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities_index.faiss",
    VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities_faiss.faiss",
)
DEFAULT_BM25_PATH = VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities_index.bm25"
DEFAULT_LUCENE_INDEX_PATH = VERSION_INDEX_DIR / "lucene_entidades"
# Optional path for FAISS inverted lists data produced by on-disk IVF indexes
DEFAULT_FAISS_IVFDATA = VERSION_INDEX_DIR / "dbpedia_2016_10_limpo_entities_index.ivfdata"
