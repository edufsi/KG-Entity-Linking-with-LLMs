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
- `data/indexes`: índices e mapeamentos gerados.
- `resultados`: métricas, logs e relatórios de execução.
- `legacy`: arquivos antigos preservados para consulta.

## Avaliar um método

```powershell
DBPEDIA_VERSION=2016_04 python scripts/avaliar_benchmark.py --dataset_path data/raw/dataset_validacao_ablacao.json --dataset_module src.adapters.lcquad --method_module src.methods.llm_hybrid_bm25 --r
un_name lcquad_hybrid_bm25
```

Para QALD-9, use:

```powershell
python scripts/avaliar_benchmark.py --dataset_path data/raw/qald_9_test.json --dataset_module src.adapters.qald9 --method_module src.methods.falcon --run_name falcon_qald9
```

## Preparar índices da DBpedia

```powershell
python scripts/preparar_base.py --extractor src.kg_preparation.extractors.dbpedia_hdt --source caminho/arquivo.hdt --output_prefix data/indexes/dbpedia
```

Esse comando gera:

- `data/indexes/dbpedia_entities.json`
- `data/indexes/dbpedia_mapping.json`
- `data/indexes/dbpedia_index.faiss`
- `data/indexes/dbpedia_index.bm25`

## Métodos disponíveis

- `src.methods.falcon`: baseline pela API Falcon 2.0.
- `src.methods.llm_faiss`: extração por LLM + recuperação FAISS + filtro por LLM.
- `src.methods.llm_hybrid_bm25`: extração por LLM + FAISS + BM25 + filtro por LLM.

Os métodos com LLM local assumem Ollama em `http://localhost:11434/api/generate`.
