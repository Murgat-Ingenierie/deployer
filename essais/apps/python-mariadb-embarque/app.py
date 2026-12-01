# Registre des bassins : compte les relevés enregistrés dans MariaDB.
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pymysql


def connexion():
    return pymysql.connect(host=os.environ.get("DB_HOST", "127.0.0.1"), port=int(os.environ.get("DB_PORT", "3306")),
                           user=os.environ.get("DB_USER", "registre"), password=os.environ.get("DB_PASS", "registre"),
                           database=os.environ.get("DB_NAME", "registre"), autocommit=True)


for _ in range(30):
    try:
        c = connexion()
        break
    except pymysql.err.OperationalError:
        time.sleep(1)
with c.cursor() as cur:
    cur.execute("CREATE TABLE IF NOT EXISTS releve (id INT AUTO_INCREMENT PRIMARY KEY, bassin VARCHAR(40), valeur FLOAT)")


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        with connexion().cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM releve")
            n = cur.fetchone()[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(f"<h1>Registre des bassins</h1><p>{n} relevés</p>".encode())


HTTPServer(("0.0.0.0", 3000), Page).serve_forever()
