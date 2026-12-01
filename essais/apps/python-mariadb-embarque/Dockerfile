FROM python:3.13.18-alpine3.24
RUN apk add --no-cache mariadb mariadb-client
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["sh", "start.sh"]
