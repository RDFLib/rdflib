FROM docker.io/library/python:3.16.0a3-slim@sha256:3de9552f566e7435c779525807b5465a85ba7eb96d1698c46191b5983be6c985

# This file is generated from docker:unstable in Taskfile.yml
COPY var/requirements.txt /var/tmp/build/

RUN \
    pip install -r /var/tmp/build/requirements.txt

COPY dist/*.whl /var/tmp/build/

RUN \
    pip install --no-deps /var/tmp/build/*.whl && \
    rdfpipe --version

ENTRYPOINT [ ]
