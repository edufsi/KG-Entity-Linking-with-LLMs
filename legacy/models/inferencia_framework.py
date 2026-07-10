import json
import torch
import pandas as pd
import argparse
import os
from tqdm import tqdm
from transformers import T5Tokenizer, T5ForConditionalGeneration

class RestritorDeVocabulario:
    def __init__(self, tokenizer, vocab_relacoes):
        self.tokenizer = tokenizer
        self.vocab_size = tokenizer.vocab_size
        
        # 1. Identificar os Tokens Estruturais
        self.id_seta = tokenizer.encode(">>", add_special_tokens=False)[-1]
        self.id_sep = tokenizer.encode("[SEP]", add_special_tokens=False)[-1]
        
        print("🌳 Construindo a Trie de Relações...")
        self.trie_relacoes = {}
        for rel in vocab_relacoes:
            tokens_com_espaco = tokenizer.encode(" " + rel, add_special_tokens=False)
            tokens_sem_espaco = tokenizer.encode(rel, add_special_tokens=False)
            
            self._adicionar_na_trie(tokens_com_espaco)
            self._adicionar_na_trie(tokens_sem_espaco)
            
        print("✅ Trie construída!")

    def _adicionar_na_trie(self, tokens):
        """Adiciona uma sequência de Token IDs à árvore."""
        node = self.trie_relacoes
        for t in tokens:
            if t not in node:
                node[t] = {}
            node = node[t]
        node['END'] = True 

    def get_allowed_tokens(self, batch_id, sent_ids):
        sent_ids = sent_ids.tolist()
        
        slot_atual = 0
        idx_inicio_deste_slot = 0
        
        for i, token in enumerate(sent_ids):
            if token == self.id_sep:
                slot_atual = 0 
                idx_inicio_deste_slot = i + 1
            elif token == self.id_seta:
                slot_atual += 1 
                idx_inicio_deste_slot = i + 1
                
        if slot_atual != 1:
            return list(range(self.vocab_size))
            
        tokens_da_relacao = sent_ids[idx_inicio_deste_slot:]
        
        node = self.trie_relacoes
        for t in tokens_da_relacao:
            if t == 0: continue 
            if t in node:
                node = node[t]
            else:
                return [self.tokenizer.eos_token_id]
                
        permitidos = [k for k in node.keys() if k != 'END']
        
        if 'END' in node:
            permitidos.append(self.id_seta)
            espaco_id = self.tokenizer.encode(" ", add_special_tokens=False)
            if espaco_id:
                permitidos.append(espaco_id[0])
                
        return permitidos if permitidos else [self.tokenizer.eos_token_id]

class GeradorBase:
    """Classe base para estratégias de geração."""
    def __init__(self, model, tokenizer, device):
        self.model = model
        self.tokenizer = tokenizer
        self.device = device

    def gerar(self, row):
        raise NotImplementedError

# --- ESTRATÉGIA 1: Pura (Lê o prompt pronto do CSV) ---
class EstrategiaCSV(GeradorBase):
    def gerar(self, row):
        prompt = str(row['input_text'])
        inputs = self.tokenizer(prompt, return_tensors="pt", max_length=256, truncation=True).to(self.device)
        outputs = self.model.generate(**inputs, max_length=256, num_beams=5, early_stopping=True)
        return self.tokenizer.decode(outputs[0], skip_special_tokens=True)

# --- ESTRATÉGIA 2: Trie (Geração Restrita) ---
class EstrategiaTrie(GeradorBase):
    def __init__(self, model, tokenizer, device, restritor_obj):
        super().__init__(model, tokenizer, device)
        self.restritor = restritor_obj

    def gerar(self, row):
        prompt = str(row['input_text'])
        inputs = self.tokenizer(prompt, return_tensors="pt", max_length=256, truncation=True).to(self.device)
        
        outputs = self.model.generate(
            **inputs, 
            max_length=256, 
            num_beams=5,
            prefix_allowed_tokens_fn=self.restritor.get_allowed_tokens
        )
        return self.tokenizer.decode(outputs[0], skip_special_tokens=True)

# --- ENGINE PRINCIPAL ---
def rodar_benchmark(estrategia, arquivo_csv, arquivo_saida):
    print(f"📂 Carregando dados de teste de: {arquivo_csv}")
    df = pd.read_csv(arquivo_csv)

    print(df.head())
    resultados = []
    
    print(f"🚀 Rodando benchmark usando estratégia: {type(estrategia).__name__}")
    for index, row in tqdm(df.iterrows(), total=len(df)):
        predicao = estrategia.gerar(row)

        print(f"ground_truth: {row.get('target_text', '')}")
        print(f"prediction: {predicao}")

        resultados.append({
            "id": index,
            "input_prompt": str(row.get('input_text', '')),
            "ground_truth": str(row.get('target_text', '')),
            "prediction": predicao
        })

    print(f"💾 Salvando resultados estruturados em: {arquivo_saida}")
    with open(arquivo_saida, 'w', encoding='utf-8') as f:
        json.dump(resultados, f, indent=4, ensure_ascii=False)
    print(f"✅ Resultados salvos com sucesso!")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inferência do Modelo T5 (Framework de Avaliação)")
    
    parser.add_argument("--model_dir", type=str, required=True, help="Caminho do diretório do modelo T5 treinado")
    parser.add_argument("--input_teste", type=str, required=True, help="Caminho do CSV de teste")
    parser.add_argument("--output", type=str, required=True, help="Caminho do arquivo JSON de saída com os resultados")
    
    # Parâmetros opcionais para ligar o Trie (Restrição de Vocabulário)
    parser.add_argument("--use_trie", action="store_true", help="Ativa a geração restrita via Trie")
    parser.add_argument("--vocab", type=str, default="vocabulario_universal_local.txt", help="Caminho do TXT de vocabulário (necessário se usar Trie)")

    args = parser.parse_args()

    # Validações de existência
    if not os.path.exists(args.model_dir):
        print(f"❌ ERRO: O diretório do modelo '{args.model_dir}' não foi encontrado.")
        exit(1)
    if not os.path.exists(args.input_teste):
        print(f"❌ ERRO: O dataset de teste '{args.input_teste}' não foi encontrado.")
        exit(1)

    # 1. Carregar Modelo e Tokenizador
    print(f"🧠 Carregando modelo e tokenizador de: {args.model_dir}")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = T5Tokenizer.from_pretrained(args.model_dir, legacy=False)
    model = T5ForConditionalGeneration.from_pretrained(args.model_dir).to(device)

    # 2. Configurar Estratégia
    if args.use_trie:
        if not os.path.exists(args.vocab):
            print(f"❌ ERRO: Arquivo de vocabulário '{args.vocab}' não encontrado para a estratégia Trie.")
            exit(1)
        print("🔗 Estratégia Trie ativada. Lendo vocabulário...")
        with open(args.vocab, "r", encoding="utf-8") as f:
            vocab_relacoes = [linha.strip() for linha in f.readlines()]
            
        restritor = RestritorDeVocabulario(tokenizer, vocab_relacoes)
        estrategia = EstrategiaTrie(model, tokenizer, device, restritor)
    else:
        print("🔗 Estratégia CSV Livre ativada.")
        estrategia = EstrategiaCSV(model, tokenizer, device)

    # 3. Rodar a Avaliação
    rodar_benchmark(estrategia, args.input_teste, args.output)