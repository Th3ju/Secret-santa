FROM python:3.13-alpine
WORKDIR /app
COPY app.py .
RUN adduser -D santa && mkdir /data && chown santa /data
USER santa
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "app.py"]
