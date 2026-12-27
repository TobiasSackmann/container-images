# Official upstream image plus only the auth and PostgreSQL runtime extras.
FROM ghcr.io/mlflow/mlflow:v3.18.1@sha256:1e80413dc811c16a74a67d32092e144cd45b76bfb4fbabee23ea0d454b180607
COPY requirements-runtime.txt /tmp/requirements-runtime.txt
RUN pip install --no-cache-dir --no-deps --require-hashes -r /tmp/requirements-runtime.txt \
    && pip check \
    && python -c "import flask_wtf, wtforms, psycopg2" \
    && mkdir -p /mlflow /home/mlflow \
    && chown -R 1001:1001 /mlflow /home/mlflow
ENV HOME=/home/mlflow
WORKDIR /mlflow
USER 1001:1001
