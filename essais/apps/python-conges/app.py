import sqlite3

from flask import Flask, redirect, render_template, request

app = Flask(__name__)
DB = "conges.db"


def db():
    con = sqlite3.connect(DB)
    con.execute(
        "CREATE TABLE IF NOT EXISTS demandes (id INTEGER PRIMARY KEY, salarie TEXT, debut TEXT, fin TEXT, statut TEXT DEFAULT 'en attente')"
    )
    return con


@app.route("/")
def index():
    with db() as con:
        demandes = con.execute("SELECT id, salarie, debut, fin, statut FROM demandes ORDER BY debut").fetchall()
    return render_template("index.html", demandes=demandes)


@app.route("/demandes", methods=["POST"])
def ajouter():
    with db() as con:
        con.execute(
            "INSERT INTO demandes (salarie, debut, fin) VALUES (?, ?, ?)",
            (request.form["salarie"], request.form["debut"], request.form["fin"]),
        )
    return redirect("/")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
