# Paper experiments

The generation notebooks were run on **Kaggle**, with a GPU (T4 ×2 or P100) and Ollama serving Qwen3.6-27B. The notebook in `01_kaggle_environment` records the exact environment. The execution and measurement scripts run on any machine with Python 3.13.

## 01_kaggle_environment
`kaggle_environment.ipynb` prints the hardware, OS, Python, Ollama, model and package versions reported in the paper.

## 02_representative_examples
One hand-picked example per bug type, run for many calls to draw the aging curves shown in the paper.

```bash
cd 02_representative_examples
pip install -r requirements.txt
python run_experiments.py        # runs every example in codigos/ (settings in config.py)
python plot.py                   # writes figuras/ ; numbers used in the text: figuras/valores_para_o_texto.txt
```

## 03_statistical_validation
This is the protocol of the statistical validation.

Generation:
- 50 independent generations per bug type on the same base method:
  - memory and thread leaks: MBPP/11 `remove_Occ`;
  - file descriptor leak: MBPP/72 `dif_Square`;
  - numerical drift: MBPP/432 `median_trapezium`.
- Failed generations are not replaced (`--exact-attempts`).

Measurement:
- The healthy program is executed 50 times, and each aging program is executed once.
- Each run makes 50,000 calls (5,000 for file descriptors).
- The final value of the indicator is compared with a one-sided Mann-Whitney U test (`alternative='less'`).

- `generation/`: one notebook per bug type and seed.
  - Drift uses the v2 slow-onset prompt, merged from seeds 101/102/104; only the first 50 attempts are used, in order.
  - `numerical_drift_first_round/` keeps the v1 drift run (24/50 valid), which motivated the v2 prompt.
- `execution/`:
  - `worker.py` runs one program under limits: 4 GB, 20k threads, 15k fds, 600 s.
  - `run_execution.py` runs everything and builds the tables and boxplots.
  - `statistical_execution.ipynb` is the same process as a Kaggle notebook.

```bash
cd 03_statistical_validation/execution
python run_execution.py          # reads ../../../data/statistical_validation/inputs, writes results/
```

Results are in `data/statistical_validation/results/`:
- `tabela_estatistica.csv`
- `tabela_funil.csv`
- `execucoes_protocolo.csv`
- the boxplots

## 04_ast_vs_llm_rag
Comparison between an AST-based mutation baseline and the LLM+RAG pipeline, one notebook per bug type. The metrics are validity, diversity and complexity (radon).

## 05_detection_codebert_static
These experiments use `data/detection/aging_evaluation_dataset.csv` (v6): 278 programs, 179 aging and 99 healthy. This is the version reported in the paper.
`data/detection/aging_evaluation_dataset_v7.csv` is an extended version with 320 programs (200 aging, 120 healthy). It adds the complementary generation batches `ml4`, `fl4`, `tl4` and `nd4` to v6.
To run on v7, pass it as the argument of `static_analysis.py` or change the CSV path in the notebook.
- `codebert_detection.ipynb` fine-tunes CodeBERT for binary detection, using stratified k-fold.
- `static_analysis.py` is the static-analysis baseline.
  - Tools: Pylint with all W/E checks, Pylint with 4 selected rules, Flake8 (F codes), and Bandit.
  - Versions: Pylint 4.1.3, Flake8 7.4.1, Bandit 1.9.4.

```bash
pip install pylint==4.1.3 flake8==7.4.1 bandit==1.9.4 pandas
python static_analysis.py ../../data/detection/aging_evaluation_dataset.csv
```
