import os
import importlib

# 1. Lê a versão da variável de ambiente (usa "2016_04" como padrão se não for definida)
versao_escolhida = os.environ.get("DBPEDIA_VERSION", "2016_10_limpo")

# 2. Monta o nome do arquivo que será importado (sem o .py)
nome_do_modulo = f"config_{versao_escolhida}"

try:
    # 3. Importa o módulo dinamicamente
    config_module = importlib.import_module(nome_do_modulo)
except ImportError:
    raise ImportError(f"❌ Erro: O arquivo de configuração '{nome_do_modulo}.py' não foi encontrado.")

# 4. A mágica: copia todas as variáveis (que não começam com '_') do módulo importado 
# para o namespace global deste arquivo config.py
globals().update({k: v for k, v in vars(config_module).items() if not k.startswith('_')})

print(f"Configuracao carregada para a versao: {versao_escolhida.replace('_', '-')}")
