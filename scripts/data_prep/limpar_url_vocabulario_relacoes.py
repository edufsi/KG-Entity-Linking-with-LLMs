prefixos_permitidos = ("dbo:", "dbp:", "rdf:", "foaf:")

with open("vocabulario_universal_local.txt", "r", encoding="utf-8") as f:
    linhas = f.readlines()

# Filtra mantendo apenas as relações que começam com os prefixos que você treinou
linhas_limpas = [linha for linha in linhas if linha.startswith(prefixos_permitidos)]

with open("vocabulario_universal_limpo.txt", "w", encoding="utf-8") as f:
    f.writelines(linhas_limpas)

print(f"Limpeza concluída! Sobraram {len(linhas_limpas)} relações perfeitas.")