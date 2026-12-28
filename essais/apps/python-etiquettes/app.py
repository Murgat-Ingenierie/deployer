import socket

from flask import Flask, redirect, render_template_string, request

app = Flask(__name__)
IMPRIMANTE = ("172.16.1.50", 9100)  # imprimante Zebra de l'atelier

PAGE = """<!doctype html><html lang="fr"><title>Étiquettes</title><h1>Étiquettes de bac</h1>
<form method="post" action="/imprimer"><input name="lot" placeholder="Numéro de lot" required><button>Imprimer</button></form></html>"""


@app.route("/")
def accueil():
    return render_template_string(PAGE)


@app.route("/imprimer", methods=["POST"])
def imprimer():
    with socket.create_connection(IMPRIMANTE, timeout=5) as s:
        s.sendall(f"^XA^FO50,50^A0N,60,60^FD{request.form['lot']}^FS^XZ".encode())
    return redirect("/")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
