FROM docker.io/library/python:3.16.0a3-slim@sha256:3de9552f566e7435c779525807b5465a85ba7eb96d1698c46191b5983be6c985

COPY docker/latest/requirements.txt /var/tmp/build/

RUN \
    pip install --no-deps -r /var/tmp/build/requirements.txt && \
    rdfpipe --version

ENTRYPOINT [ ]
