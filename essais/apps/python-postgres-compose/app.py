# Espèces élevées à la pisciculture, lues dans PostgreSQL.
import html
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import psycopg

URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres")


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        with psycopg.connect(URL) as c:
            especes = [nom for (nom,) in c.execute("SELECT nom FROM espece ORDER BY nom")]
        corps = "<h1>Espèces</h1><ul>" + "".join(f"<li>{html.escape(n)}</li>" for n in especes) + "</ul>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(corps.encode())


HTTPServer(("0.0.0.0", 5000), Page).serve_forever()
