#!/bin/sh

# Inicia o servidor Ollama em background
ollama serve &

echo "⏳ Aguardando Ollama iniciar..."
until ollama list > /dev/null 2>&1; do
  sleep 2
done
echo "✅ Ollama está pronto."

# Baixa o modelo apenas se ainda não estiver disponível
if ! ollama list | grep -q "deepseek-r1:7b"; then
  echo "📦 Baixando deepseek-r1:7b (~4GB)... isso pode levar alguns minutos."
  ollama pull deepseek-r1:7b 2>&1 | tee /proc/1/fd/1
  echo "✅ Modelo baixado com sucesso."
else
  echo "✅ Modelo deepseek-r1:7b já está disponível."
fi

# Mantém o processo principal vivo
wait