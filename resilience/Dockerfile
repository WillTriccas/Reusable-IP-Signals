FROM python:3.12-slim

WORKDIR /app
COPY resilience/simulator.py resilience/example.json /app/resilience/
USER 65534:65534
ENTRYPOINT ["python", "-B", "-m", "resilience.simulator"]
CMD ["/app/resilience/example.json"]
