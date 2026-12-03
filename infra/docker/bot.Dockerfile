FROM python:3.12-slim

WORKDIR /app
COPY apps/bot /app/apps/bot
RUN pip install --no-cache-dir -e /app/apps/bot
WORKDIR /app/apps/bot
CMD ["python", "-m", "bot.main"]

