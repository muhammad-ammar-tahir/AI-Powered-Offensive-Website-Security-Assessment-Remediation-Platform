FROM alpine:3.20

RUN apk add --no-cache nftables python3 py3-pip

WORKDIR /app
RUN pip3 install --no-cache-dir --break-system-packages fastapi uvicorn pydantic

COPY app.py ./app.py

EXPOSE 9100

CMD ["uvicorn", "app:firewall_app", "--host", "127.0.0.1", "--port", "9100"]

