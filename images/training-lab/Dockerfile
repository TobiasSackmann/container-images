# syntax=docker/dockerfile:1
FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
RUN apt-get update && apt-get install -y --no-install-recommends graphviz libgomp1 libstdc++6 git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home --shell /bin/bash jovyan
ENV VIRTUAL_ENV=/opt/venv
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    HOME=/home/jovyan \
    MPLCONFIGDIR=/home/jovyan/.cache/matplotlib \
    NUMBA_CACHE_DIR=/home/jovyan/.cache/numba \
    TRAINING_DEVICE=cpu \
    TRAINING_CPU_THREADS=2 \
    NUMBA_NUM_THREADS=2 \
    PYTHONUNBUFFERED=1
WORKDIR /opt/training-lab
COPY --from=training_source /requirements*.txt /requirements*.lock ./
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-cpu.txt
COPY --from=training_source /pyproject.toml /README.md ./
COPY --from=training_source /src ./src
COPY --from=training_source /notebooks ./notebooks
COPY --from=training_source /docs ./docs
COPY --from=training_source /scripts ./scripts
COPY --from=training_source /tests ./tests
COPY runtime /opt/image/runtime
COPY tests /opt/image/tests
COPY runtime/jupyter_server_config.py /etc/jupyter/jupyter_server_config.py
COPY --from=training_source /source-manifest.json /opt/image/source-manifest.json
ARG TRAINING_SOURCE_SHA256
ARG IMAGE_SOURCE_SHA256
LABEL org.opencontainers.image.source="https://github.com/TobiasSackmann/container-images" \
    homelab.training-source.repository="https://github.com/TobiasSackmann/pytorch-tests" \
    homelab.training-source.sha256="$TRAINING_SOURCE_SHA256" \
    homelab.image-source.sha256="$IMAGE_SOURCE_SHA256"
RUN pip install --no-deps . && pip check \
    && mkdir -p /home/jovyan/work && chown -R 1000:1000 /home/jovyan
USER 1000:1000
WORKDIR /home/jovyan/work
RUN python -c "import torch, torchlens, captum, umap, jupyterlab; from training_lab.models import build_model, VARIANTS; assert build_model(VARIANTS['reference'])(torch.zeros(2,1,28,28)).shape == (2,10); assert not torch.cuda.is_available()"
RUN --mount=type=cache,target=/tmp/mnist-cache,uid=1000,gid=1000 \
    PYTHONPATH=/opt/image/runtime TRAINING_DATA_DIR=/tmp/mnist-cache python -m pytest -q -o cache_dir=/tmp/pytest-cache /opt/training-lab/tests /opt/image/tests \
    && rm -rf /tmp/pytest-of-jovyan /tmp/pytest-cache /home/jovyan/work/mlruns /home/jovyan/work/runs
RUN --mount=type=cache,target=/tmp/mnist-cache,uid=1000,gid=1000 \
    python /opt/image/runtime/seed_workspace.py \
    && TRAINING_DATA_DIR=/tmp/mnist-cache LAB_QUICK_TEST=1 python /home/jovyan/work/pytorch-tests/scripts/execute_notebooks.py \
    && rm -rf /home/jovyan/work/pytorch-tests /home/jovyan/.ipython /home/jovyan/.local/share/jupyter/runtime \
    && python -c "from pathlib import Path; assert not list(Path('/home/jovyan/work').iterdir())"
EXPOSE 8888
CMD ["sh", "-c", "python /opt/image/runtime/seed_workspace.py && exec jupyter lab --config=/etc/jupyter/jupyter_server_config.py"]
