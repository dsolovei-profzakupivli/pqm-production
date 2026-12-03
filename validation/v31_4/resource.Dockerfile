FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm && npm install --prefix /opt/pqm-browser playwright@1.56.1 && /opt/pqm-browser/node_modules/.bin/playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/*
ENV NODE_PATH=/opt/pqm-browser/node_modules PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PQM_RESOURCE_OUTPUT=/evidence
COPY . .
CMD ["python", "-u", "-B", "validation/v31_4/resource_server.py"]
