ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
WORKDIR /app
COPY crm/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 crm/app/ ./app/
COPY --chown=10001:10001 crm/maintenance_tick.py ./maintenance_tick.py
COPY --chown=10001:10001 crm/notification_tick.py ./notification_tick.py
USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers", "--no-access-log"]
