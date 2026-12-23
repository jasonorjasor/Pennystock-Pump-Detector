# The exact Python and package versions the frozen model was trained with.
FROM python:3.14.3-slim@sha256:5e59aae31ff0e87511226be8e2b94d78c58f05216efda3b07dbbed938ec8583b
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp MPLCONFIGDIR=/tmp
WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY . .
# Results go to runs/, which may be mounted and written by any user.
RUN mkdir -p runs && chmod 777 runs
USER nobody
ENTRYPOINT ["python", "observatory.py"]
CMD ["--help"]
