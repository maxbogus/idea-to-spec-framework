# Dockerfile — образ Airflow для eval-стека (METRICS-0.5).
#
# База: apache/airflow:2.9.3-python3.11 (как в доноре thefeelingsdiary/ptcg).
# Node.js + promptfoo — для eval-кейсов; pyyaml + mlflow-клиент — для гейтов и
# трекинга. Контекст сборки — корень репозитория (docker-compose: context ../..).
FROM node:20-slim AS node

FROM apache/airflow:2.9.3-python3.11

ARG AIRFLOW_UID=1000

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl \
 && rm -rf /var/lib/apt/lists/*

# Node.js + npm — из официального образа (для promptfoo).
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# UID контейнера = хост-UID: bind-mount'ы eval-results доступны на запись.
# `~airflow` вместо буквального пути домашнего каталога — чтобы check-public
# не принял контейнерный путь за личный.
RUN usermod -u ${AIRFLOW_UID} airflow \
 && chown -R airflow:0 /opt/airflow ~airflow

USER airflow
COPY infra/airflow/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /opt/itsf
# promptfoo ставится из lock-файла (воспроизводимо); /opt/itsf не перекрывается bind-mount'ом.
COPY package.json package-lock.json /opt/itsf/
RUN npm ci --no-audit --no-fund

ENV PYTHONPATH="/opt/itsf/scripts:${PYTHONPATH}" \
    AIRFLOW__CORE__LOAD_EXAMPLES=False \
    AIRFLOW__CORE__DAGS_FOLDER=/opt/itsf/infra/airflow/dags \
    MLFLOW_TRACKING_URI=http://mlflow:5000 \
    ITSF_MLFLOW=1
