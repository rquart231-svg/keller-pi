# Debian statt python:slim: libgpiod (GPIO am Pi 5) und smbus kommen fertig als Pakete, nichts wird kompiliert.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-libgpiod python3-smbus python3-yaml python3-pymysql python3-requests python3-paho-mqtt \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
CMD ["python3", "-u", "main.py"]
