# EntityLinking

Projeto experimental para investigar linkagem de entidades em perguntas sobre a DBpedia, com foco em LC-QuAD 1.0, QALD-9 e recuperação auxiliada por contexto sintético gerado por LLMs.

## Estrutura

- `src/adapters`: leitura e padronização dos datasets.
- `src/common`: regras compartilhadas da DBpedia, como normalização de URIs.
- `src/kg_preparation`: extração da base e construção de índices FAISS/BM25.
- `src/methods`: métodos avaliáveis pelo runner, todos com `describe_myself`, `carregar_recursos` e `executar_pipeline`.
- `src/pipeline`: runner de avaliação e utilitários comuns.
- `src/retrieval`: recuperação BM25 e FAISS.
- `scripts`: comandos de entrada para preparar base, avaliar benchmark e converter logs.
- `data/raw`: datasets de entrada.
- `data/patches`: patches e mappings manuais usados para cobrir lacunas dos datasets.
- `data/reports`: relatórios auxiliares de auditoria e validação dos dados.
- `data/dumps`: dumps locais usados em etapas de preparação.
- `data/indexes`: fallback local para índices e mapeamentos gerados.
- `resultados`: métricas, logs e relatórios de execução.
- `legacy`: arquivos antigos preservados para consulta.

## Avaliar um método

```powershell
python src/pipeline/runner.py --dataset_path lcquad-uris-test-data.json --dataset_module src.adapters.lcquad --method_module src.methods.llm_hybrid_bm25 --run_name hybrid_10_10
```

O runner procura o dataset informado diretamente e, se o arquivo não estiver na raiz, também resolve nomes simples dentro de `data/raw`.

Para escolher a versão da DBpedia, defina `DBPEDIA_VERSION` antes da execução:

```powershell
$env:DBPEDIA_VERSION = "2016_04"
python src/pipeline/runner.py --dataset_path data/raw/lcquad-uris-test-data.json --dataset_module src.adapters.lcquad --method_module src.methods.llm_hybrid_bm25 --run_name lcquad_hybrid_bm25
```

Por padrão, as configs procuram índices em `/mnt/d/data/indexes` no WSL/Linux, em `D:\data\indexes` no Windows, e só depois em `data/indexes` dentro do repositório. Para usar outro local, defina `DBPEDIA_INDEX_ROOT`.

Para QALD-9, use:

```powershell
python src/pipeline/runner.py --dataset_path data/raw/qald-9-test.json --dataset_module src.adapters.qald9 --method_module src.methods.falcon --run_name falcon_qald9
```

## Preparar índices da DBpedia

```powershell
python scripts/preparar_base.py --extractor src.kg_preparation.extractors.dbpedia_hdt --source caminho/arquivo.hdt --output_prefix data/indexes/dbpedia
```

Esse comando gera (exemplos de nomes):

- `data/indexes/dbpedia_entities.json`
- `data/indexes/dbpedia_mapping.json`
- `data/indexes/dbpedia_index.faiss`
- `data/indexes/dbpedia_index.bm25`
- `data/indexes/dbpedia_index.ivfdata`  (opcional — contém inverted lists quando o índice FAISS foi construído com OnDiskInvertedLists)

Nota: o indice BM25 e atualmente gerado com `rank_bm25` (BM25Okapi) e salvo como um arquivo serializado (`.bm25`) via `joblib`. Esse arquivo contem o objeto BM25 e a lista de URIs ordenadas, e e lido por `src.retrieval.bm25_utils`.

Se você construiu um índice FAISS do tipo IVF com on-disk inverted lists (como no script `2treinar.py`), garanta que o arquivo `.ivfdata` apareça no mesmo prefixo do `.faiss` (ex.: `meu_indice.faiss` e `meu_indice.ivfdata`) ou passe o caminho explícito via a configuração do método (`caminho_faiss_ivfdata`) ou variável de ambiente usada no `config.py`.
## Métodos disponíveis

- `src.methods.falcon`: baseline pela API Falcon 2.0.
- `src.methods.llm_faiss`: extração por LLM + recuperação FAISS + filtro por LLM.
- `src.methods.llm_hybrid_bm25`: extração por LLM + FAISS + BM25 + filtro por LLM.

Os métodos com LLM local assumem Ollama em `http://localhost:11434/api/generate`.
