FROM python:3.12-slim
WORKDIR /desk
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements*.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app app
COPY tests tests
COPY examples examples
COPY scripts scripts
COPY docs docs
RUN useradd --create-home desk
USER desk
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8080"]
