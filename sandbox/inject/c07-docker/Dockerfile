FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir rich==99.0.0
COPY . .
RUN pip install --no-cache-dir -e .
