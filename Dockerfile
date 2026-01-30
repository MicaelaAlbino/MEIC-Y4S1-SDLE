FROM python:3.13

WORKDIR /app

# Install the application dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy in the source code
COPY src ./src
COPY data ./data

EXPOSE 8080

# Environment variables for dev mode
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FASTAPI_ENV=development \
    UVICORN_RELOAD=True


# Setup an app user so the container doesn't run as the root user
RUN useradd app
USER app

# Run the FastAPI app
CMD ["uvicorn", "src.server:app", "--host", "0.0.0.0", "--port", "8080", "--reload"]