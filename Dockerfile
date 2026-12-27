# syntax=docker/dockerfile:1
FROM node:22-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/models
COPY pyproject.toml ./
COPY fieldline ./fieldline
RUN pip install --no-cache-dir .
# Put the search models in the image, so the container never downloads anything.
RUN python -c "from fieldline.search import Models; m = Models(); m.query('a'); m.scores('a', ['b'])"
COPY --from=ui /ui/dist ./ui/dist
COPY sample-data ./sample-data
# Real results are added when the repository has them; otherwise the sample is shown.
RUN --mount=type=bind,source=.,target=/src if [ -d /src/site/data ]; then mkdir -p site && cp -r /src/site/data site/data; fi
RUN useradd --create-home app && mkdir state && chown app state && chmod -R a+rX /models
USER app
EXPOSE 8080
HEALTHCHECK --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/data/meta.json')"]
CMD ["fieldline", "serve", "--host", "0.0.0.0", "--corrections", "state/corrections.jsonl"]
