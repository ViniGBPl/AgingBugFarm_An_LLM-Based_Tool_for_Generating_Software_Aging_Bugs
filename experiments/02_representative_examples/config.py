"""Configuração dos experimentos. É o único arquivo que você precisa editar."""

# ── Experimentos ───────────────────────────────────────────────────────────
# Cada experimento roda o código saudável (healthy.py) e as versões com bug da pasta
# codigos/<bug_type>/<tarefa>/, chamando a função `entry` `iterations` vezes.
# Como no artigo, a função é chamada sempre com a MESMA entrada (`inputs` tem um único caso de teste
# do MBPP). Se colocar mais de uma entrada, elas são usadas em rodízio.
EXPERIMENTS = {
    "memory_leak": {
        "folder": "codigos/memory_leak/MBPP_11",
        "entry": "remove_Occ",
        "inputs": [("hello", "l")],
        "iterations": 50_000,
        "metric": "rss_mb",
    },
    "thread_leak": {
        "folder": "codigos/thread_leak/MBPP_11",
        "entry": "remove_Occ",
        "inputs": [("hello", "l")],
        "iterations": 50_000,
        "metric": "rss_mb",          # o artigo mostra RAM para o thread leak; as threads ativas também ficam no CSV
    },
    "file_leak": {
        "folder": "codigos/file_leak/MBPP_72",
        "entry": "dif_Square",
        "inputs": [(5,)],
        "iterations": 5_000,
        "metric": "fds",
    },
    "numerical_drift": {
        "folder": "codigos/numerical_drift/MBPP_432",
        "entry": "median_trapezium",
        "inputs": [(15, 25, 35)],
        "iterations": 50_000,
        "metric": "abs_error",       # erro acumulado = |saída com bug - saída saudável|
    },
}

# ── Versão de cada tipo usada nas figuras do artigo ────────────────────────
# Nome do arquivo (sem .py). São as versões cujos códigos estão nas listings do artigo.
CHOSEN = {
    "memory_leak": "v5_front_insert_list",
    "thread_leak": "v2_orphan_daemon_thread",
    "file_leak": "v1_class_instance_handles",
    "numerical_drift": "v1_float32_ticker",
}

# ── Execução ───────────────────────────────────────────────────────────────
SAMPLES = 200            # nº de pontos medidos ao longo de cada execução
TIMEOUT_S = 1800         # tempo máximo de cada execução (s); se estourar, o que já foi medido é mantido
MAX_THREADS = 100_000    # trava de segurança; o próprio sistema costuma recusar novas threads antes disso
THREAD_STACK_KB = 256    # pilha de cada thread no thread leak (KB). No Windows a pilha padrão é grande e o processo
                         # cai com ~7.500 threads; com uma pilha menor o sistema passa a só recusar novas threads.
                         # Coloque None para usar o padrão do sistema.
MAX_FDS = 15_000         # trava de segurança para o file leak
MAX_RSS_MB = 3_000       # trava de segurança de RAM (MB); ajuste à RAM do seu PC
RESULTS_DIR = "resultados"
FIGURES_DIR = "figuras"
