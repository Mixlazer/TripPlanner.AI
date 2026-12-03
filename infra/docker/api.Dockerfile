FROM python:3.12-slim

WORKDIR /app

COPY packages/shared/python /app/packages/shared/python
COPY packages/shared/cities /app/packages/shared/cities
COPY services/agents /app/services/agents
COPY apps/api /app/apps/api

RUN pip install --no-cache-dir -e /app/packages/shared/python -e /app/services/agents -e /app/apps/api

WORKDIR /app/apps/api
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

