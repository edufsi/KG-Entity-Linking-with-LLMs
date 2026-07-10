import torch
import argparse
import os
from datasets import load_dataset
from transformers import T5Tokenizer, T5ForConditionalGeneration, Seq2SeqTrainingArguments, Seq2SeqTrainer

def preparar_dados_para_treino(arquivo_treino, arquivo_teste, modelo_nome):
    print(f"📥 Carregando datasets e o tokenizador do {modelo_nome}...")
    dataset = load_dataset("csv", data_files={"train": arquivo_treino, "test": arquivo_teste})
    
    # O T5 usa SentencePiece, e a biblioteca atual recomenda usar o prefixo legacy ou T5TokenizerFast
    tokenizador = T5Tokenizer.from_pretrained(modelo_nome, legacy=False)

    def tokenizar_batch(batch):
        # Tokeniza a pergunta (Input)
        inputs = tokenizador(batch["input_text"], max_length=256, truncation=True, padding="max_length")
        # Tokeniza a estrutura SPARQL linearizada (Target)
        targets = tokenizador(batch["target_text"], max_length=256, truncation=True, padding="max_length")
        
        inputs["labels"] = targets["input_ids"]
        return inputs

    print("⚙️ Tokenizando os dados (isso pode levar um minutinho)...")
    dataset_tokenizado = dataset.map(tokenizar_batch, batched=True, remove_columns=["input_text", "target_text"])
    
    return dataset_tokenizado, tokenizador

def treinar_modelo(arquivo_treino, arquivo_teste, diretorio_saida, modelo_nome="google-t5/t5-base", epochs=5, batch_size=16):
    dataset_tokenizado, tokenizador = preparar_dados_para_treino(arquivo_treino, arquivo_teste, modelo_nome)
    
    print("🧠 Carregando o modelo T5 para a GPU...")
    modelo = T5ForConditionalGeneration.from_pretrained(modelo_nome)

    # Hiperparâmetros otimizados
    argumentos_treino = Seq2SeqTrainingArguments(
        output_dir=diretorio_saida,
        eval_strategy="epoch",      # Avalia no fim de cada época
        learning_rate=3e-4,         # Taxa de aprendizado padrão para T5
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=batch_size,
        weight_decay=0.01,
        save_total_limit=2,         # Guarda apenas os 2 melhores modelos
        num_train_epochs=epochs,
        predict_with_generate=True, # Necessário para modelos Seq2Seq
        fp16=True,                  # MAGIA NEGRA: Precisão 16-bits para RTX
        logging_steps=50,
    )

    trainer = Seq2SeqTrainer(
        model=modelo,
        args=argumentos_treino,
        train_dataset=dataset_tokenizado["train"],
        eval_dataset=dataset_tokenizado["test"],
        processing_class=tokenizador,
    )

    print("🚀 Iniciando o Fine-Tuning! Acompanhe a barra de progresso...")
    trainer.train()

    print(f"💾 Treino concluído! Salvando modelo final em: {diretorio_saida}")
    trainer.save_model(diretorio_saida)
    tokenizador.save_pretrained(diretorio_saida)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fine-Tuning do T5 para geração de caminhos da DBpedia")
    
    parser.add_argument("--input_treino", type=str, required=True, help="Caminho para o CSV de treino")
    parser.add_argument("--input_teste", type=str, required=True, help="Caminho para o CSV de teste (validação)")
    parser.add_argument("--output_dir", type=str, required=True, help="Diretório onde o modelo treinado será salvo")
    
    # Parâmetros opcionais para facilitar testes
    parser.add_argument("--model_name", type=str, default="google-t5/t5-base", help="Modelo base do HuggingFace")
    parser.add_argument("--epochs", type=int, default=5, help="Número de épocas")
    parser.add_argument("--batch_size", type=int, default=16, help="Tamanho do batch")

    args = parser.parse_args()

    # Verifica os arquivos
    if not os.path.exists(args.input_treino) or not os.path.exists(args.input_teste):
        print("❌ ERRO: Os arquivos de dataset (treino ou teste) não foram encontrados.")
        exit(1)

    # Verifica se a GPU está visível
    if not torch.cuda.is_available():
        print("⚠️ AVISO CRÍTICO: CUDA não encontrado. O PyTorch não está vendo a RTX. O treino será na CPU e levará dias!")
    else:
        print(f"✅ GPU Detectada: {torch.cuda.get_device_name(0)}")
        
    treinar_modelo(
        arquivo_treino=args.input_treino, 
        arquivo_teste=args.input_teste, 
        diretorio_saida=args.output_dir, 
        modelo_nome=args.model_name,
        epochs=args.epochs,
        batch_size=args.batch_size
    )