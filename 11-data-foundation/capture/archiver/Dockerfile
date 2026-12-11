FROM python:3.12.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt \
    && adduser --disabled-password --gecos "" --uid 10001 archiver

COPY archiver.py .
COPY inspect_archive.py .
COPY replay_archive.py .
COPY tests ./tests

USER 10001:10001

CMD ["python", "archiver.py"]
