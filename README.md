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

By default, as in the paper, the aging symptom is not checked during generation: it is measured afterwards, by executing the programs (see `experiments/03_statistical_validation`). The optional `--require-symptom` flag (on in the 16 GB profile) also runs a quick probe on each candidate (3,000 calls for memory and drift, 300 for threads and file descriptors) and discards those that show no symptom.

This repository has the tool and the material for the experiments in the paper.

---

## 1. Running the tool with Docker (recommended)

Requirements: Docker and Docker Compose. Pick the profile that matches your computer:

| Profile | Hardware | Generation model | Compose files |
|---|---|---|---|
| **NVIDIA GPU** (recommended) | NVIDIA GPU with ~16 GB of VRAM + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/) | Qwen3.6-27B (paper model) | `docker-compose.yml` + `docker-compose.gpu.yml` |
| **32 GB of RAM** (CPU only) | 32 GB of RAM or more | Qwen3.6-27B (paper model) | `docker-compose.yml` |
| **16 GB of RAM** (CPU only) | 16 GB of RAM | Qwen3-8B (lighter, results differ from the paper) | `docker-compose.yml` + `docker-compose.ram16.yml` |

On CPU, each generation can take several minutes. The execution and measurement scripts in `experiments/` do not need the LLM and run on any CPU.

**Windows (Docker Desktop with WSL2).** By default, Docker can use only half of the computer's RAM. Create `C:\Users\<your user>\.wslconfig` with the line below, then run `wsl --shutdown` and reopen Docker Desktop:

```
[wsl2]
memory=24GB      # 32 GB profile (use 12GB for the 16 GB profile)
```

```bash
git clone https://github.com/ViniGBPl/AgingBugFarm_An_LLM-Based_Tool_for_Generating_Software_Aging_Bugs.git
cd AgingBugFarm_An_LLM-Based_Tool_for_Generating_Software_Aging_Bugs
```

**NVIDIA GPU:**

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d ollama   # first run downloads ~17 GB of models
docker compose -f docker-compose.yml -f docker-compose.gpu.yml run --rm benchmark
```

**32 GB of RAM:**

```bash
docker compose up -d ollama                                                   # first run downloads ~17 GB of models
docker compose run --rm benchmark
```

**16 GB of RAM:**

```bash
docker compose -f docker-compose.yml -f docker-compose.ram16.yml up -d ollama # first run downloads ~5 GB of models
docker compose -f docker-compose.yml -f docker-compose.ram16.yml run --rm benchmark
```

Use the same `-f` files in every command of a session. `docker compose logs -f ollama` shows the model download.

The menu asks for:
- the action: generate + export CSV / generate only / export only;
- the bug type(s);
- how many bugs to generate;
- optionally, a fixed MBPP task id;
- the seed;
- whether to use *exact attempts*, which makes N generation attempts instead of retrying until N valid bugs exist.

Outputs:

```
output/<run>/records/<bug_type>_NNN.json      # one JSON record per accepted aging-injected method
output/<run>/dataset_<bug_type>_pares.csv     # healthy/aging pairs of that run (label 0/1)
output/<run>/rag_attempts.json                # log of every attempt (patterns, directives, status, failure reason)
output/<run>/codes_orig/, codes_rag/          # original and aging-injected programs as .py files
output/dataset_aging_benchmark.csv                 # all JSON records consolidated (export step)
output/dataset_aging_pairs.csv                     # all healthy/aging pairs merged (detection format)
```

`<run>` names the configuration, e.g. `memory_leak_qwen3.6-27b_n10_seed50`. Running the same configuration again resumes an interrupted run; a different configuration gets its own folder.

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
| `--gen-model` | Ollama generation model (default: the profile's model) |
| `--require-symptom` | also discard candidates whose quick probe shows no aging symptom (off by default, as in the paper; on in the 16 GB profile) |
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
Dockerfile, docker-compose.yml (default, Qwen3.6-27B), docker-compose.gpu.yml (NVIDIA), docker-compose.ram16.yml (16 GB, Qwen3-8B), ollama-entrypoint.sh
experiments/           notebooks and scripts of the paper
data/                  datasets and results of the paper
legacy/                first version of the tool (DeepSeek-R1 7B prompt-only generator), kept for reference
```

