FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py sprich.py laden.py ./
# Die Stimme (115 MB) lädt der Dienst beim ersten Start in dieses Volume (laden.py), danach braucht er kein Internet
RUN mkdir /modell && chown nobody /modell
VOLUME /modell
ENV STIMME_MODELL=/modell/de_DE-thorsten-high.onnx
USER nobody
CMD ["python3", "main.py"]
