# Throwaway computer for one suspicious item. Built once, started fresh for every item.
# The Playwright image ships Chromium and the ffmpeg build Playwright records video with.
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/home/pwuser

# strace watches AI tools; node/npm run JavaScript packages and MCP servers; ffmpeg makes MP4s.
RUN apt-get update \
 && apt-get install -y --no-install-recommends strace ffmpeg nodejs npm ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir playwright==1.63.0

WORKDIR /sandbox
COPY --chown=root:root . /sandbox
RUN chmod -R a-w /sandbox

# Never root. No AWS credentials, keys or user data are ever placed in this image.
USER pwuser
ENTRYPOINT ["python", "/sandbox/entrypoint.py"]
CMD ["link"]
