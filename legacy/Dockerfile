FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p \
    tasks/memory_leak \
    tasks/file_leak \
    tasks/numerical_drift \
    tasks/thread_leak

CMD ["python", "generate.py"]
