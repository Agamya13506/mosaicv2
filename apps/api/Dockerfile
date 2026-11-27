FROM python:3.12-slim
WORKDIR /srv/mosaic
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY apps/api/requirements.txt apps/api/requirements.txt
COPY ml/requirements.txt ml/requirements.txt
RUN pip install --no-cache-dir -r apps/api/requirements.txt
COPY ml/mosaic_ml ml/mosaic_ml
COPY apps/api/app apps/api/app
COPY apps/collector/mosaic_collector apps/collector/mosaic_collector
ENV PYTHONPATH=/srv/mosaic/apps/api:/srv/mosaic/ml:/srv/mosaic/apps/collector
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
