FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Dependencies and the speech model come first so code changes reuse these cached layers.
# The speech engine and model are only for the transcriber service (build arg WHISPER_MODEL,
# e.g. "small"); other images skip both.
ARG WHISPER_MODEL=""
ENV WHISPER_MODEL=${WHISPER_MODEL} WHISPER_DOWNLOAD_ROOT=/models
COPY pyproject.toml ./
RUN if [ -n "$WHISPER_MODEL" ]; then pip install --no-cache-dir ".[transcription]"; \
    else pip install --no-cache-dir .; fi
RUN if [ -n "$WHISPER_MODEL" ]; then \
      python -c "import os; from faster_whisper import WhisperModel; WhisperModel(os.environ['WHISPER_MODEL'], device='cpu', compute_type='int8', download_root='/models')"; \
    fi
COPY config ./config
COPY apps ./apps
COPY manage.py ./manage.py
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
