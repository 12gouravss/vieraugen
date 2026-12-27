FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-api.txt
COPY . .
RUN useradd -m app && mkdir /data && chown app /data
USER app
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
