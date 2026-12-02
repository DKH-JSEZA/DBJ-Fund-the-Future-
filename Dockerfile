FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Demo-friendly defaults: runs with zero settings (SQLite in /tmp, demo accounts seeded on start).
# For a pilot set DATABASE_URL to PostgreSQL, APP_ENV=production and SEED_DEMO=0 (seeding refuses in production).
ENV DATABASE_URL=sqlite:////tmp/dbj.db UPLOAD_DIR=/tmp/uploads SEED_DEMO=1
WORKDIR /srv
RUN useradd --create-home --uid 10001 app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER app
EXPOSE 8000
# Run migrations, then serve. Put TLS termination (nginx / load balancer) in front.
CMD ["sh", "-c", "alembic upgrade head && if [ \"$SEED_DEMO\" = 1 ]; then python -m scripts.seed; fi && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
