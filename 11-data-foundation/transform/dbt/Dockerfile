FROM python:3.12.10-slim-bookworm

WORKDIR /usr/app

RUN apt-get update \
    && apt-get install --no-install-recommends -y git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt

ENTRYPOINT ["dbt"]
