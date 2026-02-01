#!/bin/bash
# Example Docker usage for diffapi

# Build a minimal container
docker run --rm -v $(pwd)/.diffapi:/app/.diffapi python:3.11-slim bash -c "
  pip install diffapi && \
  diffapi record https://jsonplaceholder.typicode.com/users/1 && \
  diffapi diff https://jsonplaceholder.typicode.com/users/1
"

# Or use it in a multi-stage Dockerfile:
# FROM python:3.11-slim
# RUN pip install diffapi
# COPY watch-config.json /app/config.json
# WORKDIR /app
# CMD ["diffapi", "watch", "config.json", "--check"]
