FROM python:3.12-alpine
COPY core.py server.py index.html defaults.json /app/
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]
