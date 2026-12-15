FROM python:3.13-slim
ARG ROLE
COPY actor.py /actor.py
COPY ${ROLE}.json /catalog.json
USER 10001
CMD ["python", "-u", "/actor.py"]
