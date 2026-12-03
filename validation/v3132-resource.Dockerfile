FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PQM_RESOURCE_OUTPUT=/evidence
CMD ["python", "-u", "-B", "validation/v3132_resource_server.py"]
