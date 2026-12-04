FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY validation/v31_4/sheet_scope/constraints.txt /constraints.txt
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -c /constraints.txt -r /requirements.txt
COPY . .
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PQM_SCOPE_OUTPUT=/evidence PQM_SCOPE_WORK=/work
CMD ["python","-u","-B","validation/v31_4/sheet_scope/service.py","--configuration","fop","--scenario","A"]
