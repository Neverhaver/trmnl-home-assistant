ARG BUILD_FROM
FROM $BUILD_FROM

RUN apk add --no-cache python3

COPY relay.py /relay.py

CMD ["python3", "-u", "/relay.py"]
