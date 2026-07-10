# Exemplo de como funciona um Cross-Encoder
from sentence_transformers import CrossEncoder

# Carrega um modelo treinado especificamente para ranqueamento de relevância
reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')

pergunta = "What sport is known for being?"
relacoes_hdt = ["dbo:sport", "dbo:knownFor", "dbp:birthPlace", "dbo:team"]

# Você passa os pares [Pergunta, Relação]
pares = [[pergunta, rel] for rel in relacoes_hdt]

# Ele devolve um score de relevância bruta para cada par
scores = reranker.predict(pares)


print(scores)