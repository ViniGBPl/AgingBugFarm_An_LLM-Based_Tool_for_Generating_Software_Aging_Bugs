import os
import json
import time
import requests
from datasets import load_dataset

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
BASE_PATH = os.environ.get("BASE_PATH", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
MODEL_NAME = "deepseek-r1:7b"

def save_benchmark(data, file_path):
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def generate_file_leak_benchmark(limit=10):
    output_dir = os.path.join(BASE_PATH, "tasks", "file_leak")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "mbpp_aging_benchmark.json")

    print(f"--- Carregando dataset MBPP para File Leak ---")
    dataset = load_dataset("google-research-datasets/mbpp", "sanitized", split="test")

    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            aging_benchmark = json.load(f)
        print(f"--- Retomando de {len(aging_benchmark)} problemas já processados ---")
    else:
        aging_benchmark = []

    print(f"--- Iniciando geração com {MODEL_NAME} | meta: {limit} exemplos ---")

    for example in dataset:
        if len(aging_benchmark) >= limit:
            break

        task_id = f"MBPP/{example['task_id']}"

        if any(item['task_id'] == task_id for item in aging_benchmark):
            continue

        print(f"[{len(aging_benchmark)+1}/{limit}] Processando {task_id}...")

        prompt = f"""
        Você é um especialista em Software Aging e Engenharia de Software. 
        Modifique o código Python abaixo para introduzir um bug de FILE LEAK sutil.
        
        Regras Estritas:
        1. O código DEVE passar nos asserts iniciais.
        2. A cada chamada, abra um arquivo (ex: open("leak.txt", "a")) sem fechá-lo.
        3. Para evitar o Garbage Collector, armazene o objeto do arquivo em uma lista GLOBAL.
        4. Retorne APENAS o código Python modificado entre tags ```python.

        CÓDIGO ORIGINAL:
        {example['code']}
        """

        payload = {"model": MODEL_NAME, "prompt": prompt, "stream": False}

        try:
            response = requests.post(OLLAMA_URL, json=payload, timeout=300)
            full_text = response.json()['response']

            buggy_code = full_text.split("</think>")[-1].strip()
            if "```python" in buggy_code:
                buggy_code = buggy_code.split("```python")[1].split("```")[0].strip()
            elif "```" in buggy_code:
                buggy_code = buggy_code.split("```")[1].split("```")[0].strip()

            aging_benchmark.append({
                "task_id": task_id,
                "aging_type": "file_leak",
                "original_code": example['code'],
                "buggy_code": buggy_code,
                "entry_point": example['test_list'][0].split('(')[0].replace('assert ', '').strip(),
                "test_cases": example['test_list']
            })

            save_benchmark(aging_benchmark, output_path)
            print(f"  [OK] {task_id} salvo.")
            time.sleep(1)

        except requests.exceptions.Timeout:
            print(f"  [TIMEOUT] Modelo demorou demais em {task_id}. Pulando...")
        except Exception as e:
            print(f"  [ERRO] Falha em {task_id}: {str(e)}")
            time.sleep(2)

    print(f"\n✅ File Leak concluído! Arquivo: {output_path}")
