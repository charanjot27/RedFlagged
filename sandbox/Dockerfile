# Throwaway computer for one suspicious item. Built once, started fresh for every item.
# Build from the repository root (the tool and app checks need src/redflagged):
#   docker build -f sandbox/Dockerfile -t redflagged-sandbox .
# The Playwright image ships Chromium and the ffmpeg build Playwright records video with.
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/home/pwuser \
    PYTHONPATH=/opt/redflagged/src

# strace watches AI tools; node/npm run JavaScript packages and MCP servers; ffmpeg makes MP4s.
# Security updates first: the base image is not rebuilt every time Ubuntu publishes fixes.
# Python packages in /usr/local come from pip, not apt, so pip may manage them here.
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends strace ffmpeg nodejs npm ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && PIP_BREAK_SYSTEM_PACKAGES=1 pip install --no-cache-dir --upgrade playwright==1.63.0 filelock \
      certifi msgpack setuptools urllib3 \
 && PIP_BREAK_SYSTEM_PACKAGES=1 pip uninstall -y virtualenv \
 && rm -rf /root/.cache

WORKDIR /sandbox
COPY --chown=root:root sandbox /sandbox
COPY --chown=root:root src/redflagged /opt/redflagged/src/redflagged
RUN chmod -R a-w /sandbox /opt/redflagged

# Never root. No AWS credentials, keys or user data are ever placed in this image.
USER pwuser
ENTRYPOINT ["python", "/sandbox/entrypoint.py"]
CMD ["link"]
