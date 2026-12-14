# Python 3.11 on Debian Trixie.
# Pin this tag to its verified linux/amd64 manifest digest before building
# a release image; see the hardening branch's build notes.
FROM python:3.11.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install application dependencies before copying application source.
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

# Run the service with a dedicated unprivileged identity.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app \
       --home-dir /app --no-create-home --shell /usr/sbin/nologin app \
    && chown app:app /app

COPY --chown=app:app . .

USER 10001:10001

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
