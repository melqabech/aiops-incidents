# API d'analyse d'incidents (FastAPI). Les données RCAEval, les modèles entraînés et le LLM
# sont montés en volume : voir README (« Lancer avec Docker »).
# Image complète (gcc inclus) : llama-cpp-python se compile sans étape apt ; cmake vient de pip.
FROM python:3.13
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY api ./api
COPY dashboard ./dashboard
COPY knowledge_base ./knowledge_base
COPY reports ./reports
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
