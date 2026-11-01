FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install '.[meta]'

RUN useradd --create-home --uid 10001 asistente
RUN mkdir -p /app/data && chown asistente:asistente /app/data
USER asistente

CMD ["asistente-consola"]
