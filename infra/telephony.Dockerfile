# The phone line for 'Add Red Flagged to the call' (docs/calls.md). Build from the repository root:
#   docker buildx build --platform linux/amd64 -f infra/telephony.Dockerfile -t redflagged-telephony .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[aws,telephony]" \
 && useradd --system --uid 10001 phoneline

# No secrets in the image: the Twilio token and fingerprint key come from Secrets Manager at run time.
USER phoneline
EXPOSE 8093
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8093/healthz', timeout=3)"
CMD ["python", "-m", "redflagged.entrypoints.telephony_server"]
