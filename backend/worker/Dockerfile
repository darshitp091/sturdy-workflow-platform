FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /opt/sturdy
COPY runner.py /opt/sturdy/runner.py

USER 65534:65534
ENTRYPOINT ["python", "-I", "/opt/sturdy/runner.py"]