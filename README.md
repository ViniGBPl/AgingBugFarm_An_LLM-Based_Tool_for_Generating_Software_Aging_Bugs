# AgingBugFarm

**AgingBugFarm** is an LLM-based tool that generates Python programs with **software aging bugs**. It starts from healthy MBPP programs and injects four kinds of aging bug:

| Bug type | Aging indicator |
|---|---|
| `memory_leak` | resident memory (RSS) grows across calls |
| `thread_leak` | number of live threads grows |
| `file_leak` | number of open file descriptors grows |
| `numerical_drift` | relative numerical error accumulates slowly |

Generation is done with **Qwen3.6-27B** (Q4_K_M, through Ollama) and **RAG** over a knowledge base of aging-bug patterns (embeddings from `nomic-embed-text`).

Each candidate program is validated before it is kept:
1. It runs in an isolated subprocess.
2. It must return the same outputs as the original program on the MBPP test inputs (numerical drift: relative tolerance 1e-6), so the functional behaviour is unchanged.
3. It must not be an AST duplicate of a program already kept.

The aging symptom itself is not checked during generation. It is measured afterwards, by executing the programs (see `experiments/03_statistical_validation`).

This repository has the tool and the material for the experiments in the paper.

---

## 1. Running the tool with Docker (recommended)

Requirements: Docker and Docker Compose. The default setup runs on **any computer (CPU only)**.

Generation with Qwen3.6-27B on CPU needs about 17 GB of free RAM and is very slow: each LLM call can take several minutes. For real use, an **NVIDIA GPU** is recommended, with about 16 GB of GPU memory and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/).

The execution and measurement scripts in `experiments/` do not need the LLM and run on any CPU.

```bash
git clone https://github.com/ViniGBPl/AgingBugFarm_An_LLM-Based_Tool_for_Generating_Software_Aging_Bugs.git
cd AgingBugFarm_An_LLM-Based_Tool_for_Generating_Software_Aging_Bugs
```

**CPU only (any computer):**

```bash
docker compose up -d ollama                  # downloads qwen3.6:27b and nomic-embed-text on the first run (~17 GB)
docker compose run --rm benchmark            # interactive menu
```

**With an NVIDIA GPU (recommended):**

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d ollama
docker compose run --rm benchmark            # interactive menu
```

The menu asks for:
- the action: generate + export CSV / generate only / export only;
- the bug type(s);
- how many bugs to generate;
- optionally, a fixed MBPP task id;
- the seed;
- whether to use *exact attempts*, which makes N generation attempts instead of retrying until N valid bugs exist.

Outputs:

```
output/<bug_type>/records/<bug_type>_NNN.json      # one JSON record per accepted aging-injected method
output/<bug_type>/dataset_<bug_type>_pares.csv     # healthy/aging pairs of that run (label 0/1)
output/<bug_type>/rag_attempts.json                # log of every attempt (patterns, directives, status, failure reason)
output/<bug_type>/codes_orig/, codes_rag/          # original and aging-injected programs as .py files
output/dataset_aging_benchmark.csv                 # all JSON records consolidated (export step)
output/dataset_aging_pairs.csv                     # all healthy/aging pairs merged (detection format)
```

Each JSON record stores:
- `method_id` (MBPP task) and `entry_point`;
- `original_code` and `aging_code`;
- `bug_type`;
- `explanation`: title and description of the knowledge-base pattern(s) used to inject the bug;
- `expected_aging_effect`;
- metadata: `pattern_ids`, `directives`, `attempt`, `gen_time_s`, `model`, `seed`.

### Non-interactive use (CLI)

```bash
docker compose run --rm benchmark python -m agingbugfarm.cli --bug-type memory_leak --n-bugs 10 --seed 50
docker compose run --rm benchmark python -m agingbugfarm.cli --bug-type all --n-bugs 5 --n-tasks 20
docker compose run --rm benchmark python -m agingbugfarm.cli --bug-type file_leak --task-id 72 --n-bugs 50 --exact-attempts
docker compose run --rm benchmark python export_csv.py
```

| Flag | Meaning |
|---|---|
| `--bug-type` | `memory_leak`, `thread_leak`, `file_leak`, `numerical_drift` or `all` |
| `--n-bugs` | valid bugs wanted per task (with `--exact-attempts`, the number of attempts) |
| `--n-tasks` | how many MBPP tasks to sample |
| `--task-id` | use one fixed MBPP task, as in the statistical validation |
| `--seed` | random seed for task, pattern and directive sampling |
| `--exact-attempts` | make exactly N attempts and keep failures out (no replacement) |
| `--no-dedupe` | turn off AST deduplication |

## 2. Running without Docker

```bash
python -m venv .venv && source .venv/bin/activate     # Python 3.13
pip install -r requirements.txt
ollama pull qwen3.6:27b && ollama pull nomic-embed-text
export OLLAMA_URL=http://localhost:11434/api/generate
python generate.py
```

## 3. How generation works (short version)

1. A healthy MBPP program is selected.
2. The RAG step retrieves aging-bug patterns from the bug type's knowledge base:
   - 41 patterns for memory, 5 for each of the other types;
   - sampling ∝ exp(s/T) with T = 0.5, a usage penalty (1+u)^2, and a second pattern with probability 0.5.
3. The prompt describes the pattern(s) in natural language (no code snippets) and adds diversity directives: 12 themes × 7 code shapes × 3 sizes.
4. Qwen3.6-27B writes the aging version (temperature 0.9, top-p 0.95).
   - Timeouts are 600/900/1200 s per call and up to 4 tries per program.
5. The program is validated:
   - the program runs in an isolated subprocess with a 20 s timeout;
   - it returns the same outputs as the original on the MBPP test inputs (drift: relative tolerance 1e-6);
   - it is not an AST duplicate of a program already kept;
   - a failed candidate is discarded and a new one is generated, up to 4×N attempts (`--exact-attempts`: exactly N, no replacement).

The code lives in `agingbugfarm/pipelines/<bug_type>.py`, one module per bug type, and `agingbugfarm/cli.py` drives them.

## 4. Paper experiments

See [`experiments/README.md`](experiments/README.md). It maps each folder to a section of the paper:

| Folder | Paper |
|---|---|
| `experiments/01_kaggle_environment` | environment / reproducibility details |
| `experiments/02_representative_examples` | representative examples and their aging curves |
| `experiments/03_statistical_validation` | statistical validation (50 generations per bug type, Mann-Whitney) |
| `experiments/04_ast_vs_llm_rag` | AST-based mutation vs. LLM+RAG |
| `experiments/05_detection_codebert_static` | detection with CodeBERT and static analysers |
| `data/` | generated programs, executions and result tables used in the paper |

Detection datasets: `data/detection/aging_evaluation_dataset.csv` (v6, 278 programs, used in the paper) and `aging_evaluation_dataset_v7.csv` (v7, 320 programs, extended).

## 5. Repository layout

```
agingbugfarm/          tool (pipelines per bug type + CLI)
generate.py            interactive menu
export_csv.py          merges output/*/dataset_*_pares.csv
Dockerfile, docker-compose.yml (CPU), docker-compose.gpu.yml (NVIDIA override), ollama-entrypoint.sh
experiments/           notebooks and scripts of the paper
data/                  datasets and results of the paper
legacy/                first version of the tool (DeepSeek-R1 7B prompt-only generator), kept for reference
```

