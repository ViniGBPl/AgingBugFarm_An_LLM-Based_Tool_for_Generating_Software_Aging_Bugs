# AgingBugFarm — gráficos dos exemplos representativos

Roda o código saudável e as 5 versões com bug de cada tipo, mede a degradação a cada chamada e gera a figura do artigo.

## 1. Instalar (uma vez)

```bash
cd agingbugfarm_graficos
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/mac: source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Rodar os experimentos

```bash
python run_experiments.py                  # todos (leva poucos minutos)
python run_experiments.py file_leak        # só um tipo
```

Cada versão roda em um processo separado. Os resultados vão para `resultados/<tipo>/<versao>.csv`
(uma linha por amostra: iteração, tempo, RAM, threads, descritores abertos, erro numérico)
e um `_resumo.csv` por tipo.

## 3. Gerar os gráficos

```bash
python plot.py
```

Em `figuras/`:
- Os 6 painéis da Figura 2 do artigo, no mesmo padrão dos gráficos antigos (saudável em verde, com bug em vermelho) e **com os mesmos nomes de arquivo usados no `main.tex`**: `memory_leak_ram.jpeg`, `thread_leak_ram.jpeg`, `file_descriptor_leak_ram.jpeg`, `file_descriptor_leak_fd_count.jpeg`, `numerical_drift_ram.jpeg` e `numerical_drift_accumulated_error.jpeg`. É só copiar para a pasta do artigo.
- `valores_para_o_texto.txt`: valores inicial, final e pico de cada painel, para preencher os [TODO] do artigo.
- `<tipo>_todas_versoes.png`: as 5 versões juntas, só para conferência.

Se uma execução parar antes do fim (trava de segurança ou crash), o ponto de parada aparece marcado com um X no gráfico.

## Configuração (`config.py`)

- `EXPERIMENTS`: pasta dos códigos, função, entrada e nº de iterações de cada tipo. Como no artigo, cada função é chamada sempre com a mesma entrada.
- `CHOSEN`: qual versão aparece em cada figura (nome do arquivo sem `.py`). Já está com as versões cujos códigos estão nas listings do artigo.
- Travas de segurança: `MAX_RSS_MB`, `MAX_THREADS`, `MAX_FDS`. Quando uma versão passa do limite, ela para e o que foi medido até ali fica salvo. Ajuste `MAX_RSS_MB` à RAM do seu PC.

## Códigos (`codigos/`)

| Tipo | Função | Origem |
|---|---|---|
| memory_leak | MBPP/11 `remove_Occ` | dataset_avaliacao_unificado_v6 |
| thread_leak | MBPP/11 `remove_Occ` | dataset_avaliacao_unificado_v6 |
| file_leak | MBPP/72 `dif_Square` (e MBPP/11 como alternativa) | notebook file_leak MBPP/72 |
| numerical_drift | MBPP/432 `median_trapezium` | notebook numerical_drift (MBPP/12 não é numérica) |

O nome de cada arquivo diz o padrão do RAG usado (ex.: `v3_lru_cached_handle.py`).

## Observações

- No Windows, "descritores abertos" é medido como *handles* do processo (`psutil.num_handles`). Os valores absolutos podem ser diferentes dos do Linux, mas o crescimento aparece igual.
- No file leak MBPP/72, as versões v2 e v4 guardam o arquivo num dicionário indexado pela entrada. Com só 3 entradas em rodízio, elas abrem poucos descritores e param de crescer.
- No numerical drift, o erro acumulado é |saída com bug − saída saudável| para a mesma entrada.
- No thread leak, a versão do artigo cria 3 threads por chamada; com 50.000 iterações ela bate na trava de `MAX_THREADS` (20.000 threads) por volta da iteração 6.750. Aumente `MAX_THREADS` só se o seu PC aguentar.
