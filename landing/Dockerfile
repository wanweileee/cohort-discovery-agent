# Cloud Run image for the canonical landing page + /demo/trigger endpoint.
# Built from the repo root: gcloud builds submit --tag gcr.io/gc-rapid-agent/cohort-agent-landing
# Then deploy:                gcloud run deploy cohort-agent-landing --image ... --region us-central1 --allow-unauthenticated
#
# Note we build from the repo root (not from landing/) because the FastAPI
# app imports `agent.main.run_cycle`, which lives in agent/. Set the build
# context to the repo root in cloudbuild or via gcloud.

FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY agent /app/agent
COPY detail_pages /app/detail_pages
COPY landing /app/landing
COPY config.yaml /app/config.yaml

ENV PORT=8080
EXPOSE 8080

CMD ["sh", "-c", "uvicorn landing.app:app --host 0.0.0.0 --port ${PORT}"]
