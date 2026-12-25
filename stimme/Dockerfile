FROM python:3.12-slim
WORKDIR /app
# Stimme beim Bauen einmal laden (115 MB), danach braucht der Dienst kein Internet
COPY laden.py .
RUN python3 laden.py
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py sprich.py ./
ENV STIMME_MODELL=/modell/de_DE-thorsten-high.onnx
USER nobody
CMD ["python3", "main.py"]
