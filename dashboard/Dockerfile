FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY templates templates
ENV PORT=8080
# Cloud Run sets $PORT. 2 workers x 8 threads per container.
CMD exec gunicorn --bind :$PORT --workers 2 --threads 8 --timeout 60 app:app
