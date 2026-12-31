FROM eclipse-temurin:21-jre-jammy

WORKDIR /opt/fuseki
ARG ARCHIVE=apache-jena-fuseki-6.3.0.tar.gz
ARG SHA512=18bb611a667d70842243b423fecd36c247e43d495d12889908e38711b57bea547d07641bd8b6dcacba6e40c019e6fce736adb3240e63799676bfba31c3e3bc7f
RUN set -eu; \
    fetch() { curl -fsSL --connect-timeout 30 --max-time 120 --retry 3 --retry-max-time 120 -o /tmp/fuseki.tgz "$1"; }; \
    fetch "https://dlcdn.apache.org/jena/binaries/$ARCHIVE" || \
        fetch "https://archive.apache.org/dist/jena/binaries/$ARCHIVE"; \
    echo "$SHA512  /tmp/fuseki.tgz" | sha512sum -c -; \
    tar -xzf /tmp/fuseki.tgz --strip-components=1; \
    rm /tmp/fuseki.tgz

COPY union.ttl .
ENV FUSEKI_HOME=/opt/fuseki FUSEKI_BASE=/opt/fuseki/run
RUN mkdir -p "$FUSEKI_BASE/database"
ENTRYPOINT ["bash", "./fuseki-server"]
CMD ["--mem", "--update", "/db"]
