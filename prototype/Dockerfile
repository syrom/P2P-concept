FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
# Text recognition for scanned invoices, with English, French, German and Spanish
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-deu tesseract-ocr-spa && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY prototype/requirements.txt prototype/
RUN pip install --no-cache-dir -r prototype/requirements.txt
COPY db db
COPY processes processes
COPY docs/diagrams docs/diagrams
COPY prototype prototype
RUN useradd --system --no-create-home p2p && mkdir -p /data && chown p2p /data
USER p2p
WORKDIR /srv/prototype
EXPOSE 8000
HEALTHCHECK --interval=30s --start-period=40s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]
# One worker by design: DuckDB belongs to one process, and one lock keeps the order of the event log
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
