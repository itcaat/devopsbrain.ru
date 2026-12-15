FROM node:24-bookworm
ENV GIT_AUTHOR_NAME=Lab GIT_AUTHOR_EMAIL=lab@example.org \
    GIT_COMMITTER_NAME=Lab GIT_COMMITTER_EMAIL=lab@example.org \
    PYTHONDONTWRITEBYTECODE=1
COPY actor.py demo.py /opt/
USER 1000:1000
CMD ["python3", "-u", "/opt/actor.py"]
