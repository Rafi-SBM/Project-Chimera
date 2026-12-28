FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/app/.cache/huggingface
COPY requirements.txt ./
RUN python -c "from pathlib import Path; Path('/tmp/torch.txt').write_text('\n'.join(line for line in Path('requirements.txt').read_text().splitlines() if line.startswith('torch==')))" && pip install --no-cache-dir -r /tmp/torch.txt --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY scripts scripts
COPY alembic.ini nasa_osdr_publications.json ./
COPY data/runtime_bundle.tar.gz data/runtime_bundle.tar.gz
RUN python scripts/prepare_runtime.py --warm-models
RUN useradd --create-home chimera && chown -R chimera:chimera /app
USER chimera
EXPOSE 8000
CMD ["bash", "scripts/start_backend.sh"]
