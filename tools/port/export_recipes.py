"""Export expression data only. Importers still require current source controls."""
import json
from pathlib import Path
import sqlite3
import sys


def export(path):
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        return {key: json.loads(answer) for key, answer in db.execute(
            "select id,answer from recipes order by id")}


if __name__ == "__main__":
    print(json.dumps(export(sys.argv[1]), indent=2))
