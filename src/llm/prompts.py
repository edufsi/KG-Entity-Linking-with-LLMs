PROMPT_EXTRACAO_TEMPLATE = """You are an expert in Named Entity Recognition for DBpedia entity linking.
Return only JSON in this format:
{"entities": [{"name": "...", "description": "..."}]}

Question: {pergunta}
"""

PROMPT_FILTRAGEM_TEMPLATE = """You are an expert in Knowledge Graph Disambiguation for DBpedia.
Select only the DBpedia URIs that answer or anchor the question.
Return only compact DBpedia URIs such as dbr:Barack_Obama or dbo:spouse.

Question: {pergunta}
Extracted Concepts: {conceitos}
Candidates Retrieved: {candidatos}
Output:
"""
