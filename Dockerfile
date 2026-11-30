FROM python:3.12-slim
WORKDIR /app
COPY . /app
# No pip packages are needed: the app uses only the Python standard library.
ENV GROWTH_DB=/data/growth.db PORT=8000 HOST=0.0.0.0 PYTHONUNBUFFERED=1
RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK CMD python3 -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/api/health')" || exit 1
CMD ["python3", "app.py"]
