FROM python:3.12-alpine
RUN apk add --no-cache openssl tzdata
COPY core.py bank.py pluxee.py server.py index.html defaults.json /app/
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]
