# 🧪 Benchmark Aging — Gerador de Bugs

Ferramenta para geração automática de benchmarks de **Software Aging** usando o dataset MBPP e o modelo local **DeepSeek-R1:7b** via Ollama.

Gera código Python com bugs intencionais de:
- **Memory Leak** — vazamento de memória via listas globais
- **File Leak** — descritores de arquivo nunca fechados
- **Numerical Drift** — acúmulo de erro de precisão float
- **Thread Leak** — threads zumbis que nunca terminam

O resultado é exportado em **JSON** (por categoria) e em **CSV** unificado, pronto para uso como dataset de treinamento.

---

## ⚙️ Pré-requisitos

- [Docker](https://docs.docker.com/get-docker/)
- [Docker Compose](https://docs.docker.com/compose/install/)
- ~5GB de espaço em disco (modelo DeepSeek ~4GB)
- Conexão com a internet (apenas no primeiro uso, para baixar o modelo e o dataset)

> **GPU NVIDIA (opcional):** se tiver uma placa compatível, a geração é muito mais rápida.  
> Instale o [NVIDIA Container Toolkit](https://docs.nvidia.com/datacuda/container-toolkit/install-guide.html) e descomente o bloco `deploy` no `docker-compose.yml`.

---

## 🚀 Como usar

### 1. Clone o repositório

```bash
git clone https://github.com/ViniGBPl/Aging-Benchmark-Generator.git
cd Aging-Benchmark-Generator
```

### 2. Crie o arquivo CSV vazio (necessário apenas na primeira vez)

```bash
echo "" > dataset_aging_benchmark.csv
```

### 3. Suba os containers

```bash
docker compose up -d --build
```

Na **primeira execução**, isso vai:
1. Baixar a imagem do Ollama
2. Baixar o modelo `deepseek-r1:7b` (~4GB) — **pode demorar alguns minutos**
3. Manter o container pronto para uso

### 4. Abra o menu interativo

```bash
docker exec -it benchmark python generate.py
```

O menu vai aparecer completo:

```
=======================================================
     🧪 Benchmark Aging — Gerador de Bugs
=======================================================

O que deseja fazer?
  [1] Gerar bugs e exportar CSV
  [2] Apenas gerar bugs (JSON)
  [3] Apenas exportar CSV (JSONs já existentes)

Opção: 1

Quais tipos de bug deseja gerar?
  [1] Memory Leak
  [2] File Leak
  [3] Numerical Drift
  [4] Thread Leak
  [5] Todos

Opção (ex: 1 3 5): 5

Quantos exemplos deseja gerar por tipo de bug?
  ⚠️  Mais exemplos = mais tempo de geração
  💡 Recomendado para testes: 5 a 10
  📦 Para benchmark completo: 30+

Quantidade (padrão: 10): 10
```

### 5. Encontre os arquivos gerados

**JSONs** por categoria em `tasks/`:
```
tasks/
├── memory_leak/mbpp_aging_benchmark.json
├── file_leak/mbpp_aging_benchmark.json
├── numerical_drift/mbpp_aging_benchmark.json
└── thread_leak/mbpp_aging_benchmark.json
```

**CSV unificado** na raiz do projeto:
```
dataset_aging_benchmark.csv
```

O CSV contém as colunas `bug_type`, `index`, `task_id`, `aging_type`, `code_type`, `code` e `label` — compatível com pipelines de treinamento como CodeBERT.

---

## 🔁 Rodar novamente

Para gerar mais exemplos depois:

```bash
docker exec -it benchmark python generate.py
```

O script detecta automaticamente os JSONs já existentes e **retoma de onde parou** — sem reprocessar exemplos já gerados. Para exportar o CSV com os dados acumulados, escolha a opção `[3]` no menu.

> O modelo **não é baixado de novo** nas execuções seguintes — ele fica salvo no volume `ollama_data`.

---

## 📁 Estrutura do projeto

```
Aging-Benchmark-Generator/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── ollama-entrypoint.sh          ← inicializa o Ollama e baixa o modelo
├── generate.py                   ← menu interativo (ponto de entrada)
├── json_to_csv.py                ← converte os JSONs em CSV unificado
├── dataset_aging_benchmark.csv   ← dataset exportado
├── scripts/
│   ├── vazamento_memoria.py
│   ├── vazamento_arquivo.py
│   ├── vazamento_numerico.py
│   └── vazamento_thread.py
└── tasks/                        ← JSONs gerados
    ├── memory_leak/
    ├── file_leak/
    ├── numerical_drift/
    └── thread_leak/
```
