FROM python:3.12-alpine
WORKDIR /app
COPY oci_hunter.py /app/oci_hunter.py
ENV PYTHONUNBUFFERED=1
# mount your OCI config and notify.json at runtime, e.g.
#   docker run -d --restart unless-stopped --name oci-hunter \
#     -v ~/.oci:/root/.oci:ro -v "$PWD/notify.json:/app/notify.json:ro" \
#     oci-arm-hunter --loop 300
ENTRYPOINT ["python3", "/app/oci_hunter.py"]
CMD ["--loop", "300"]
