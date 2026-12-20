FROM python:3.13-slim
WORKDIR /app
COPY frontend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY database.py activity.py jobs.py progress.py worker.py summarize.py scheduler.py interest.py ./
COPY frontend/app.py frontend/services.py ./frontend/
COPY frontend/templates ./frontend/templates
COPY frontend/static ./frontend/static
WORKDIR /app/frontend
ENV PYTHONPATH=/app
EXPOSE 8800
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8800", "--workers", "1"]
