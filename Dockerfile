# syntax=docker/dockerfile:1.7
#
# mdbookpdf with everything it needs: WeasyPrint (Pango), Noto fonts for
# every script, Mermaid CLI (Chromium) and PlantUML (Java + Graphviz).
#
#   docker build -t mdbookpdf .
#   docker run --rm -v "$PWD:/work" mdbookpdf build docs --output book.pdf --style corporate
#
FROM python:3.12-slim-bookworm

ARG PLANTUML_VERSION=1.2024.7
ARG MERMAID_CLI_VERSION=11.4.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PUPPETEER_SKIP_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    MDBOOKPDF_PUPPETEER_CONFIG=/etc/mdbookpdf/puppeteer.json \
    PLANTUML_JAR=/opt/plantuml/plantuml.jar \
    MDBOOKPDF_CACHE_DIR=/tmp/mdbookpdf-cache

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 libjpeg62-turbo libopenjp2-7 \
      fontconfig fonts-dejavu-core fonts-noto-core fonts-noto-cjk fonts-noto-mono \
      default-jre-headless graphviz \
      nodejs npm chromium \
      ca-certificates curl \
 && npm install -g "@mermaid-js/mermaid-cli@${MERMAID_CLI_VERSION}" \
 && mkdir -p /opt/plantuml /etc/mdbookpdf \
 && curl -fsSL -o /opt/plantuml/plantuml.jar \
      "https://github.com/plantuml/plantuml/releases/download/v${PLANTUML_VERSION}/plantuml-${PLANTUML_VERSION}.jar" \
 && printf '#!/bin/sh\nexec java -Djava.awt.headless=true -jar %s "$@"\n' "$PLANTUML_JAR" > /usr/local/bin/plantuml \
 && chmod +x /usr/local/bin/plantuml \
 && printf '{"args":["--no-sandbox","--disable-gpu","--disable-dev-shm-usage"]}\n' > /etc/mdbookpdf/puppeteer.json \
 && apt-get purge -y curl \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/* /root/.npm \
 && fc-cache -f

WORKDIR /opt/mdbookpdf
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . && rm -rf /opt/mdbookpdf/build

# Tests and samples are included so the image can test itself:
#   docker run --rm --entrypoint sh mdbookpdf -c "pip install pytest && pytest /opt/mdbookpdf/tests"
COPY tests ./tests
COPY samples ./samples

RUN useradd --create-home --uid 1000 mdbookpdf && mkdir -p /work && chown mdbookpdf /work
USER mdbookpdf
WORKDIR /work

ENTRYPOINT ["mdbookpdf"]
CMD ["--help"]
