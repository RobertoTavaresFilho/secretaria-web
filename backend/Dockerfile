FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY config ./config
COPY apps ./apps
COPY manage.py ./manage.py
RUN pip install --no-cache-dir .
# Speech model only for the transcriber service (build arg WHISPER_MODEL, e.g. "small").
ARG WHISPER_MODEL=""
ENV WHISPER_MODEL=${WHISPER_MODEL} WHISPER_DOWNLOAD_ROOT=/models
RUN if [ -n "$WHISPER_MODEL" ]; then       python -c "import os; from faster_whisper import WhisperModel; WhisperModel(os.environ['WHISPER_MODEL'], device='cpu', compute_type='int8', download_root='/models')";     fi
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
