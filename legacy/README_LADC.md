# AgingBugFarm: An LLM-Based Tool for Generating Software Aging Bugs

Tool for automatic generation of **Software Aging** benchmarks using the MBPP dataset and the local **DeepSeek-R1:7b** model via Ollama.

Generates Python code with intentional bugs of:
- **Memory Leak** — memory leak via global lists
- **File Leak** — file descriptors that are never closed
- **Numerical Drift** — accumulation of float precision error
- **Thread Leak** — zombie threads that never terminate

The result is exported as **JSON** (per category) and as a unified **CSV**, ready to use as a training dataset.

Among the datasets, three can be used for this evaluation: `dataset_aging_benchmark_small.csv`, which contains two examples of each type of bug; `balanced_validated_dataset (1).csv`, which was validated in two stages; and `extended_generated_dataset.csv`, which provides a larger set of examples but underwent a more limited validation process.

For `balanced_validated_dataset (1).csv`, the generated code was validated in two stages. First, the generated code was tested to verify whether it produced the same outputs as the original code, ensuring that its original functionality was preserved. Subsequently, the code was evaluated to determine whether any symptoms of software aging emerged. This was done through multiple executions and by comparing the results with those of the original code.

For `extended_generated_dataset.csv`, only functional validation was performed using the available tests. Therefore, the presence or absence of software aging effects was not explicitly verified. However, this dataset provides a broader set of examples, making it useful for expanding the evaluation despite the lack of specific validation for software aging symptoms.


---

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/)
- [Docker Compose](https://docs.docker.com/compose/install/)
- ~5GB of disk space (DeepSeek model ~4GB)
- Internet connection (only for first use, to download the model and the dataset)

> **NVIDIA GPU (optional):** if you have a compatible card, generation is much faster.
> Install the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacuda/container-toolkit/install-guide.html) and uncomment the `deploy` block in `docker-compose.yml`.

---

## How to use

### 1. Clone the repository

```bash
git clone https://github.com/ViniGBPl/Aging-Benchmark-Generator.git
cd Aging-Benchmark-Generator
```

### 2. Create the empty CSV file (only needed the first time)

```bash
echo "" > dataset_aging_benchmark.csv
```

### 3. Start the containers

```bash
docker compose up -d --build
```

On the **first run**, this will:
1. Download the Ollama image
2. Download the `deepseek-r1:7b` model (~4GB) — **may take a few minutes**
3. Keep the container ready for use

### 4. Open the interactive menu

```bash
docker exec -it benchmark python generate.py
```

The full menu will appear:

```
=======================================================
      Benchmark Aging — Bug Generator
=======================================================

What do you want to do?
  [1] Generate bugs and export CSV
  [2] Only generate bugs (JSON)
  [3] Only export CSV (JSONs already exist)

Option: 1

Which bug types do you want to generate?
  [1] Memory Leak
  [2] File Leak
  [3] Numerical Drift
  [4] Thread Leak
  [5] All

Option (e.g.: 1 3 5): 5

How many examples do you want to generate per bug type?
  More examples = more generation time
  Recommended for testing: 5 to 10
   For a full benchmark: 30+

Amount (default: 10): 10
```

### 5. Find the generated files

**JSONs** per category in `tasks/`:
```
tasks/
├── memory_leak/mbpp_aging_benchmark.json
├── file_leak/mbpp_aging_benchmark.json
├── numerical_drift/mbpp_aging_benchmark.json
└── thread_leak/mbpp_aging_benchmark.json
```

**Unified CSV** in the project root:
```
dataset_aging_benchmark.csv
```

The CSV contains the columns `bug_type`, `index`, `task_id`, `aging_type`, `code_type`, `code`, and `label` — compatible with training pipelines such as CodeBERT.

---

## Running again

To generate more examples later:

```bash
docker exec -it benchmark python generate.py
```

The script automatically detects the existing JSONs and **resumes where it left off** — without reprocessing examples that were already generated. To export the CSV with the accumulated data, choose option `[3]` in the menu.

> The model is **not downloaded again** on subsequent runs — it stays saved in the `ollama_data` volume.

---

## Project structure

```
Aging-Benchmark-Generator/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── ollama-entrypoint.sh          ← initializes Ollama and downloads the model
├── generate.py                   ← interactive menu (entry point)
├── json_to_csv.py                ← converts the JSONs into a unified CSV
├── dataset_aging_benchmark.csv   ← exported dataset
├── scripts/
│   ├── vazamento_memoria.py
│   ├── vazamento_arquivo.py
│   ├── vazamento_numerico.py
│   └── vazamento_thread.py
└── tasks/                        ← generated JSONs
    ├── memory_leak/
    ├── file_leak/
    ├── numerical_drift/
    └── thread_leak/
```
