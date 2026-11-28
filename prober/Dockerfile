FROM python:3.12-slim
WORKDIR /app
COPY prober.py .
USER 65534:65534
EXPOSE 9115
CMD ["python", "-u", "prober.py"]
