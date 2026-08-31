import spacy
from abc import ABC, abstractmethod
from typing import List, Dict, Any

# =====================================================================
# 1. INTERFACE BASE (Garante a generalização)
# =====================================================================
class BaseCandidateExtractor(ABC):
    """
    Classe abstrata que define o contrato para qualquer extrator.
    Agora ele deve retornar um dicionário separando entidades e relações.
    """
    @abstractmethod
    def extract(self, question: str) -> Dict[str, List[Dict[str, Any]]]:
        """
        Retorna:
        {
            "entities": [...],
            "relations": [...]
        }
        """
        pass

# =====================================================================
# 2. A SUA IMPLEMENTAÇÃO SINTÁTICA (Estilo Falcon 2.0)
# =====================================================================
class FalconInspiredExtractor(BaseCandidateExtractor):
    """
    Extrator Híbrido Expandido:
    Gera alta densidade de candidatos (Recall alto). Deixa o BM25 fazer o desempate.
    """
    def __init__(self, spacy_model: str = "en_core_web_sm"):
        print(f"🧠 Carregando modelo sintático ({spacy_model})...")
        try:
            self.nlp = spacy.load(spacy_model)
        except OSError:
            print(f"Baixando o modelo {spacy_model}...")
            spacy.cli.download(spacy_model)
            self.nlp = spacy.load(spacy_model)
            
        self.protected_ner_types = {"PERSON", "ORG", "GPE", "LOC", "FAC", "EVENT", "WORK_OF_ART"}

    def extract(self, question: str) -> Dict[str, List[Dict[str, Any]]]:
        doc = self.nlp(question)
        candidates = {"entities": [], "relations": []}

        # ---------------------------------------------------------
        # 1. VERBOS (Relações)
        # Extraímos os verbos diretos para a lista de relações
        # ---------------------------------------------------------
        verb_indices = set()
        for token in doc:
            if token.pos_ == "VERB":
                candidates["relations"].append({
                    "text": token.lemma_,
                    "original": token.text,
                    "type": "verb",
                    "start": token.idx,
                    "end": token.idx + len(token.text)
                })
                verb_indices.add(token.i)

        # ---------------------------------------------------------
        # 2. NER DIRECT (Entidades de Alta Confiança)
        # ---------------------------------------------------------
        for ent in doc.ents:
            if ent.label_ in self.protected_ner_types:
                candidates["entities"].append({
                    "text": ent.text,
                    "type": f"ner_{ent.label_.lower()}",
                    "start": ent.start_char,
                    "end": ent.end_char
                })

        # ---------------------------------------------------------
        # 3. BLOCOS BASE (A "Não Junção")
        # ---------------------------------------------------------
        base_blocks = []
        current_block = []

        for token in doc:
            # Ignora verbos e pontuações para quebrar os blocos
            if token.pos_ in ["NOUN", "PROPN", "ADJ", "NUM"] and token.i not in verb_indices:
                current_block.append(token)
            else:
                if current_block:
                    base_blocks.append(current_block)
                    current_block = []
        if current_block:
            base_blocks.append(current_block)

        # Adiciona todos os blocos isolados (Ex: "Nobel Prize", "literature")
        for bloco in base_blocks:
            texto = doc[bloco[0].i : bloco[-1].i + 1].text
            candidates["entities"].append({
                "text": texto,
                "type": "base_compound",
                "start": bloco[0].idx,
                "end": bloco[-1].idx + len(bloco[-1].text)
            })

        # ---------------------------------------------------------
        # 4. TILING EXPANDIDO (A "Junção")
        # Se não há verbos ou pontuações no espaço entre os blocos, junta tudo!
        # ---------------------------------------------------------
        for i in range(len(base_blocks)):
            for j in range(i + 1, len(base_blocks)):
                bloco_start = base_blocks[i]
                bloco_end = base_blocks[j]
                
                # Pega tudo que está entre o final do primeiro bloco e o começo do outro
                gap_tokens = doc[bloco_start[-1].i + 1 : bloco_end[0].i]
                
                # Regra da Junção: Se o gap NÃO contiver verbos nem pontuações separadoras
                if not any(t.pos_ in ["VERB", "PUNCT"] for t in gap_tokens):
                    bloco_costurado = doc[bloco_start[0].i : bloco_end[-1].i + 1]
                    candidates["entities"].append({
                        "text": bloco_costurado.text,
                        "type": "tiled_compound",
                        "start": bloco_start[0].idx,
                        "end": bloco_end[-1].idx + len(bloco_end[-1].text)
                    })
                else:
                    # Se esbarrou num verbo ou vírgula, para de expandir a partir deste bloco
                    break

        # ---------------------------------------------------------
        # 5. ADJECTIVE STRIPPING
        # ---------------------------------------------------------
        novas_entidades = []
        for cand in candidates["entities"]:
            if cand["type"] == "base_compound":
                tokens_cand = self.nlp(cand["text"])
                if tokens_cand[0].pos_ == "ADJ" and len(tokens_cand) > 1:
                    texto_reduzido = tokens_cand[1:].text
                    start_reduzido = cand["start"] + len(tokens_cand[0].text) + 1 
                    novas_entidades.append({
                        "text": texto_reduzido,
                        "type": "stripped_noun",
                        "start": start_reduzido,
                        "end": cand["end"]
                    })
        candidates["entities"].extend(novas_entidades)

        # Remove duplicatas exatas para não sobrecarregar o BM25
        vistos = set()
        candidatos_unicos = []
        for c in candidates["entities"]:
            # Filtramos espaços em branco e duplicatas
            texto_limpo = c["text"].strip()
            if texto_limpo and texto_limpo.lower() not in vistos:
                vistos.add(texto_limpo.lower())
                candidatos_unicos.append(c)
                
        candidates["entities"] = candidatos_unicos

        return candidates

# =====================================================================
# 3. O ORQUESTRADOR DO PIPELINE
# =====================================================================
class QuestionAnalyzer:
    """
    Coordena a extração e prepara os 'hooks' para a LLM e BM25 no futuro.
    """
    def __init__(self, extractor: BaseCandidateExtractor):
        self.extractor = extractor

    def analyze(self, question: str) -> Dict[str, Any]:
        clean_question = question.strip().replace("?", "").replace("!", "")
        
        # 1. Extração Sintática Rápida
        candidates = self.extractor.extract(clean_question)
        
        # 2. [FUTURO] Ping no BM25 para cada candidato
        # Aqui você faria o loop chamando `buscar_bm25` e filtrando os Inequívocos
        
        # 3. [FUTURO] LLM Fallback
        # Se o BM25 não achar nada ou ficar ambíguo, pega a original_question
        # e joga pra LLM resolver.
        
        return {
            "original_question": question,
            "clean_question": clean_question,
            "entities": candidates["entities"],
            "relations": candidates["relations"]
        }

# =====================================================================
# TESTE RÁPIDO DO PIPELINE
# =====================================================================
if __name__ == "__main__":
    extrator_falcon = FalconInspiredExtractor("en_core_web_sm")
    pipeline = QuestionAnalyzer(extractor=extrator_falcon)

    print("\n💡 Digite uma pergunta. Tente frases com relações (verbos) e entidades compostas.")
    print("Exemplo: 'Who is the current president of the United States of America?'")
    
    while True:
        pergunta = input("\n📝 Pergunta (ou 'sair'): ")
        if pergunta.lower() in ["sair", "exit", "quit"]:
            break
        
        resultado = pipeline.analyze(pergunta)
        
        print(f"\n🔍 Analisando: '{resultado['original_question']}'")
        
        print("\n🔹 CANDIDATOS A ENTIDADE:")
        for c in resultado['entities']:
            print(f"   -> '{c['text']}' (Tipo: {c['type']})")
            
        print("\n🔸 CANDIDATOS A RELAÇÃO (VERBOS):")
        for r in resultado['relations']:
            print(f"   -> '{r['text']}' (Original: '{r['original']}')")