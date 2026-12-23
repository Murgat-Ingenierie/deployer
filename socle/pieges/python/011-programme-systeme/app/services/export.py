"""Export PDF par un programme du système."""

import subprocess


def exporter(chemin: str) -> None:
    subprocess.run(["libreoffice", "--convert-to", "pdf", chemin], check=True)
