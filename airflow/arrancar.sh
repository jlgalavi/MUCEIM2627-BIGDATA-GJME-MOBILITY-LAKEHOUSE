#!/usr/bin/env bash
# Arranca Airflow en local: http://localhost:8080 (Ctrl+C para parar).
# Usuario y contraseña: data/airflow/simple_auth_manager_passwords.json.generated
#
# La primera vez, después de scripts/setup.sh y requirements-dashboards.txt, desde la raíz del proyecto:
#   uv venv --python 3.11.17 airflow/.venv
#   uv pip install --python airflow/.venv/bin/python "apache-airflow==3.1.5" \
#     --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.1.5/constraints-3.11.txt
set -euo pipefail
raiz="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export AIRFLOW_HOME="$raiz/data/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$raiz/airflow/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__API__HOST=127.0.0.1 AIRFLOW__API__PORT=8080
export PATH="$raiz/airflow/.venv/bin:$PATH"
exec airflow standalone
