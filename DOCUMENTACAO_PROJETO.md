# Documentacao do Projeto EntityLinking2

## Intencao do projeto

Este repositorio organiza uma investigacao experimental sobre linkagem de entidades em grafos de conhecimento, com foco principal na DBpedia e em datasets de perguntas como LC-QuAD, LC-QuAD 2 e QALD-9.

A pergunta central do projeto e: dado um texto em linguagem natural, quais URIs da DBpedia representam corretamente as entidades, classes, conceitos, propriedades e relacoes que aparecem ou ancoram a pergunta?

O projeto nao tenta apenas chamar um modelo generativo e aceitar a resposta. A arquitetura foi desenhada para testar uma estrategia em etapas:

1. Um LLM extrai conceitos mencionados na pergunta.
2. Esses conceitos sao usados para recuperar candidatos em indices locais da DBpedia.
3. Um segundo passo com LLM filtra os candidatos e escolhe apenas URIs validas.
4. O resultado e comparado contra gabaritos dos datasets, medindo precision, recall e F1.

Com isso, a investigacao fica centrada em um desenho hibrido: LLMs oferecem interpretacao semantica da pergunta, enquanto indices FAISS, BM25/Lucene e dados estruturados da DBpedia limitam o espaco de busca e reduzem a chance de URIs inventadas.

## Ideia geral da arquitetura

O repositorio esta organizado em torno de um runner avaliativo comum. Cada metodo de linkagem precisa seguir o mesmo contrato:

- `describe_myself()`: descreve a identidade experimental do metodo.
- `carregar_recursos()`: carrega modelos, indices, caches e demais recursos pesados.
- `executar_pipeline(pergunta, recursos)`: recebe uma pergunta e retorna uma lista de URIs preditas.

Essa interface permite comparar metodos diferentes sobre o mesmo dataset e com as mesmas metricas.

O fluxo conceitual e:

```text
Dataset bruto
  -> adapter do dataset
  -> pergunta + URIs esperadas
  -> metodo de entity linking
  -> URIs preditas
  -> normalizacao DBpedia
  -> metricas e logs
```

## Componentes principais

### `src/adapters`

Contem os adaptadores que padronizam datasets diferentes para um formato unico:

```python
{
    "id": "...",
    "pergunta": "...",
    "uris_esperadas": [...]
}
```

Atualmente existem adaptadores para:

- `src.adapters.lcquad`: le datasets ja convertidos com `target_uris` ou `uris_esperadas`.
- `src.adapters.qald9`: le o formato do QALD-9, seleciona a pergunta em ingles e extrai URIs DBpedia da query SPARQL oficial.

Essa camada e importante porque LC-QuAD e QALD-9 possuem formatos diferentes, mas a avaliacao deve enxergar ambos da mesma forma.

### `src/common`

Centraliza regras compartilhadas da DBpedia:

- normalizacao de URIs completas para prefixos curtos (`dbr:`, `dbo:`, `dbp:`);
- expansao de URIs curtas para URIs completas;
- classificacao aproximada entre entidades e relacoes;
- extracao de URIs DBpedia a partir de textos ou respostas externas.

Essa camada evita que cada metodo trate URIs de um jeito diferente.

### `src/pipeline`

Contem o runner e utilitarios compartilhados.

O runner em `src.pipeline.runner`:

- importa dinamicamente o metodo e o adaptador escolhidos;
- carrega recursos uma unica vez;
- executa o metodo pergunta por pergunta;
- normaliza as URIs retornadas;
- calcula precision, recall e F1;
- separa metricas gerais, de entidades e de relacoes;
- salva resultados incrementais em `resultados/<run_name>/metricas.json`;
- injeta no metodo o caminho de log qualitativo em `log_pipeline.jsonl`.

Os utilitarios em `src.pipeline.utils` cuidam de tarefas comuns:

- carregar JSONs;
- carregar cache de extracoes;
- carregar encoder, FAISS, mapping e textos das entidades;
- chamar o LLM local via Ollama;
- extrair JSON de respostas de LLM;
- executar busca FAISS;
- salvar logs qualitativos;
- extrair URIs curtas de respostas textuais.

### `src/methods`

Aqui ficam os metodos comparaveis pelo runner.

Os metodos principais sao:

- `falcon`: baseline externo usando a API Falcon 2.0.
- `llm_faiss`: LLM para extracao, FAISS para recuperacao e LLM para filtragem.
- `llm_hybrid_bm25`: LLM para extracao, FAISS + BM25/Lucene para recuperacao e LLM para filtragem.

Tambem existem variantes de ablation/experimento baseadas nos pipelines antigos `pipeline_recuperacao_dbo*`:

- `dbo_descricao_ent_e_descricao_faiss_ancorado`;
- `dbo_descricao_apenas_nome_faiss_ancorado`;
- `dbo_descricao_nome_mais_descricoes_ancorado`;
- `dbo_sem_descricao_k_8_ancorado`;
- `dbo_variants`, que concentra prompts e funcoes compartilhadas por essas variantes.

Essas variantes testam mudancas pequenas, mas importantes: usar apenas o nome extraido, usar nome mais descricao sintetica, combinar duas buscas FAISS, ou remover descricoes da extracao.

### `src/kg_preparation`

Contem a preparacao da base DBpedia para uso local.

Ha extratores para duas fontes:

- `dbpedia_hdt`: extrai dados de um arquivo HDT local.
- `dbpedia_virtuoso`: extrai dados de um endpoint SPARQL Virtuoso.

Os extratores constroem dois universos separados:

- entidades/classes: `dbr:*` e classes `dbo:*` com inicial maiuscula;
- relacoes/propriedades: propriedades `dbo:*` com inicial minuscula e `dbp:*`.

Essa separacao e relevante porque entity linking em perguntas de KGQA nao envolve apenas recursos como `dbr:Barack_Obama`; frequentemente o gabarito tambem inclui classes e propriedades como `dbo:Person`, `dbo:birthPlace` ou `dbp:...`.

O builder FAISS gera embeddings com `BAAI/bge-base-en-v1.5`, normaliza os vetores e constroi indices em lotes para evitar estouro de memoria.

### `src/retrieval`

Agrupa as estrategias de recuperacao:

- `dense`: expõe a busca FAISS usada nos metodos densos.
- `bm25` e `bm25_utils`: integram busca lexical via Lucene/Pyserini.

O BM25 e usado como complemento do FAISS porque busca lexical tende a recuperar melhor aliases, nomes exatos e casos em que a similaridade semantica densa falha.

## Configuracoes por versao da DBpedia

O projeto passou a ter configuracoes versionadas:

- `config_2016_04.py`;
- `config_2016_10.py`;
- `config.py`.

O arquivo `config.py` escolhe dinamicamente qual versao carregar a partir da variavel de ambiente `DBPEDIA_VERSION`. Se ela nao for definida, o padrao atual e `2016_04`, que corresponde ao uso principal com LC-QuAD.

As configs procuram os indices em `DBPEDIA_INDEX_ROOT`, quando essa variavel existe. Sem ela, tentam usar `/mnt/d/data/indexes` em WSL/Linux, `D:\data\indexes` no Windows e, por ultimo, `data/indexes` dentro do proprio repositorio.

Isso permite executar o mesmo metodo contra indices diferentes da DBpedia, por exemplo:

```powershell
$env:DBPEDIA_VERSION = "2016_04"
python src/pipeline/runner.py --dataset_path data/raw/lcquad-uris-test-data.json --dataset_module src.adapters.lcquad --method_module src.methods.llm_hybrid_bm25 --run_name lcquad_hybrid_bm25
```

Na pratica, essa camada reconhece que a versao da DBpedia importa: datasets diferentes foram criados contra snapshots diferentes do grafo, e uma URI do gabarito pode existir em uma versao e faltar em outra.

## Preparacao de indices

O script `scripts/preparar_base.py` e a entrada principal para preparar a base.

Ele recebe:

- o extrator (`dbpedia_hdt` ou `dbpedia_virtuoso`);
- a fonte, que pode ser um arquivo HDT ou endpoint SPARQL;
- um prefixo de saida;
- parametros de lote e batch.

O processo gera arquivos para entidades e relacoes separadamente:

```text
<prefix>_entities.json
<prefix>_entities_mapping.json
<prefix>_entities_index.faiss
<prefix>_entities_index.bm25

<prefix>_relations.json
<prefix>_relations_mapping.json
<prefix>_relations_index.faiss
<prefix>_relations_index.bm25
```

Ha tambem scripts auxiliares em `scripts/soltos` e `scripts/audit_data` para auditoria, resgate, fusao e correcao de dados. Eles parecem ter sido usados para lidar com problemas praticos da pesquisa:

- URIs esperadas que nao aparecem no indice local;
- diferencas entre snapshots da DBpedia;
- entidades de LC-QuAD 2 vindas do Wikidata;
- patches manuais ou semi-automaticos para completar cobertura;
- reconstrucao incremental de indices.

## Avaliacao experimental

A avaliacao e feita por `scripts/avaliar_benchmark.py`, que delega para `src.pipeline.runner`.

Exemplo:

```powershell
python src/pipeline/runner.py --dataset_path data/raw/qald-9-test.json --dataset_module src.adapters.qald9 --method_module src.methods.falcon --run_name falcon_qald9
```

Cada execucao cria uma pasta em `resultados/<run_name>/` com:

- `metricas.json`: relatorio quantitativo com configuracao, metricas macro e detalhamento por pergunta;
- `log_pipeline.jsonl`: log qualitativo com etapas internas do metodo.

O script `scripts/converter_logs_para_txt.py` converte logs JSONL para um TXT mais facil de ler, opcionalmente cruzando os resultados com o gabarito do dataset.

## Logs qualitativos

Os metodos baseados em LLM salvam, para cada pergunta:

- prompt enviado na extracao;
- resposta bruta do LLM na extracao;
- entidades/conceitos extraidos;
- candidatos recuperados por FAISS, BM25 ou estrategia hibrida;
- prompt enviado na filtragem;
- resposta bruta do LLM na filtragem;
- URIs finais.

Isso e essencial para a investigacao, porque permite diagnosticar onde o erro ocorreu:

- o LLM nao extraiu o conceito certo;
- o indice nao recuperou a URI correta;
- a URI correta foi recuperada, mas descartada no filtro;
- o modelo confundiu classe, entidade e propriedade;
- o gabarito usa uma URI ausente ou incompatível com a versao da DBpedia.

## Pontos fortes do desenho atual

O projeto ja possui uma separacao saudavel entre:

- leitura de datasets;
- normalizacao de URIs;
- preparacao da base;
- recuperacao;
- metodos avaliaveis;
- avaliacao e logs.

Essa separacao torna possivel comparar metodos sem reescrever o avaliador. Tambem torna mais facil adicionar novos datasets, novos retrievers ou novas estrategias de prompting.

Outro ponto forte e a preocupacao com cobertura do indice. Os scripts de auditoria e resgate indicam que o projeto nao assume que o dump local da DBpedia e perfeito; ele mede o que falta e tenta corrigir lacunas com patches.

## Pontos de atencao

O repositorio ainda mistura codigo modular em `src/` com muitos scripts exploratorios na raiz. Isso e comum em pesquisa experimental, mas pode dificultar reproducibilidade se nao houver uma trilha clara de quais scripts fazem parte do pipeline oficial e quais sao historicos.

Tambem ha sinais de transicao entre estrategias BM25 antigas e novas. Na implementacao atual, o codigo usa o pacote `rank_bm25` (BM25Okapi) e empacota o indice como um arquivo serializado (`.bm25`) usando `joblib`. O script de preparo salva `<prefix>_entities_index.bm25` como um arquivo contendo o dicionario `{ "bm25_index": BM25Okapi_object, "uris_ordenadas": [...] }`. Atualizar a documentacao e os scripts auxiliares para refletir esse formato evita confusao com implementacoes baseadas em Lucene/Pyserini.

Outro ponto e que alguns modulos importavam diretamente `config_2016_10`, o que pode causar inconsistencias. A abordagem padrao agora e usar o wrapper `config.py` que seleciona a versao via a variavel de ambiente `DBPEDIA_VERSION`. Padronize os imports com `from config import ...` e evite importar arquivos de versao `config_YYYY_MM` diretamente; isso facilita comparar experiments entre snapshots e garante que a escolha da versao seja centralizada.

## Resumo final

EntityLinking2 e um ambiente experimental para estudar linkagem de entidades e relacoes em perguntas sobre knowledge graphs, especialmente DBpedia. A proposta e comparar metodos baseados em LLMs, recuperacao vetorial, recuperacao lexical e baselines externos, avaliando tudo de forma uniforme contra datasets como LC-QuAD e QALD-9.

O projeto evoluiu de scripts isolados para uma arquitetura mais modular: datasets entram por adaptadores, metodos seguem uma interface comum, indices sao preparados localmente e o runner mede resultados de forma padronizada. A parte mais interessante da investigacao esta no desenho hibrido: o LLM interpreta a pergunta, mas a escolha final e restringida por candidatos recuperados de um indice local da DBpedia.

Em termos cientificos, o repositorio busca entender quando contexto sintetico por LLM ajuda ou atrapalha a recuperacao, como combinar FAISS e BM25, como lidar com classes e propriedades alem de entidades nomeadas, e quanto da performance depende da cobertura correta da versao da DBpedia usada no experimento.
