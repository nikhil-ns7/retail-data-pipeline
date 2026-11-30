FROM apache/airflow:2.10.5-python3.12
COPY requirements.txt /tmp/retail-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==2.10.5" -r /tmp/retail-requirements.txt
COPY pipeline.py schema.sql /opt/retail/
COPY dags/ /opt/airflow/dags/
