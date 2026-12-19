"""Build a browser-only file, a loopback service, SQLite and a MySQL import."""

import csv
import gzip
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEST = ROOT / "artifact" / "release"
LIB = HERE / "vendor"
TITLE = "股票时序趋势预测系统"


def read(p):
    return (HERE / p).read_text(encoding="utf8")


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def encode(v):
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return str(v)


def mysql_import(table, columns, rows):
    location = DEST / "mysql"
    location.mkdir(exist_ok=True)
    for f in (ROOT / "deploy/mysql/init").glob("*.sql"):
        shutil.copy(f, location)
    with (location / "03-market.sql").open("w", encoding="utf8") as f:
        f.write("SET NAMES utf8mb4;\nUSE stock_trend;\nSTART TRANSACTION;\n")
        for a in range(0, len(rows), 400):
            vals = ["(" + ",".join(map(encode, row)) + ")" for row in rows[a : a + 400]]
            f.write(
                "INSERT IGNORE INTO "
                + table
                + " ("
                + ",".join("`" + c + "`" for c in columns)
                + ") VALUES\n"
                + ",\n".join(vals)
                + ";\n"
            )
        f.write("COMMIT;\n")


def export_evaluation(db):
    """Mirror the portable snapshot in a separate namespace from legacy model tables."""
    columns = {
        "config": "name VARCHAR(32) PRIMARY KEY, data JSON NOT NULL",
        "observations": "code VARCHAR(16), day DATE, values_json JSON NOT NULL, PRIMARY KEY(code,day)",
        "model_registry": (
            "model_id VARCHAR(32) PRIMARY KEY, artifact_path VARCHAR(128), "
            "window_l INT, horizons VARCHAR(32)"
        ),
        "experiment_record": "horizon INT PRIMARY KEY, metrics_json JSON NOT NULL",
        "test_predictions": "code VARCHAR(16), day DATE, results_json JSON NOT NULL, PRIMARY KEY(code,day)",
    }
    with (DEST / "mysql/04-evaluation.sql").open("w", encoding="utf8") as f:
        f.write(
            "-- Optional, import once into a clean database after the market tables.\n"
            "SET NAMES utf8mb4;\nUSE stock_trend;\n"
            "SET @previous_mode=@@SESSION.sql_mode;\n"
            "SET SESSION sql_mode='STRICT_TRANS_TABLES,NO_BACKSLASH_ESCAPES';\n"
        )
        for table, definition in columns.items():
            f.write(f"CREATE TABLE IF NOT EXISTS portable_{table} ({definition}) ENGINE=InnoDB;\n")
        f.write("START TRANSACTION;\n")
        for table in columns:
            rows = db.execute(f"SELECT * FROM {table}")
            while batch := rows.fetchmany(200):
                values = ["(" + ",".join(map(encode, row)) + ")" for row in batch]
                f.write(f"INSERT INTO portable_{table} VALUES\n" + ",\n".join(values) + ";\n")
        f.write("COMMIT;\nSET SESSION sql_mode=@previous_mode;\n")


def database(data):
    target = DEST / "service/market.sqlite"
    # Never replace a working snapshot until the entire build has succeeded.
    scratch = target.with_suffix(".sqlite.tmp")
    scratch.unlink(missing_ok=True)
    with closing(sqlite3.connect(scratch)) as db, db:
        db.executescript(
            """
        CREATE TABLE config (name TEXT PRIMARY KEY,data TEXT NOT NULL);
        CREATE TABLE observations (code TEXT,day TEXT,values_json TEXT,PRIMARY KEY(code,day)) WITHOUT ROWID;
        CREATE TABLE model_registry (model_id TEXT PRIMARY KEY,artifact_path TEXT,window_l INTEGER,horizons TEXT);
        CREATE TABLE experiment_record(horizon INTEGER PRIMARY KEY,metrics_json TEXT);
        CREATE TABLE test_predictions(code TEXT,day TEXT,results_json TEXT,PRIMARY KEY(code,day)) WITHOUT ROWID;
        """
        )
        import pandas as pd

        quotes = pd.read_parquet(ROOT / "artifact/parquet/quotes.parquet")
        quotes["trade_date"] = quotes.trade_date.astype(str)
        quotes.to_sql("index_daily", db, index=False)
        db.execute("CREATE UNIQUE INDEX uq_quote ON index_daily(asset_code,trade_date)")
        columns = list(quotes.columns)
        mysql_import("index_daily", columns, db.execute("SELECT * FROM index_daily").fetchall())
        import re

        info = (ROOT / "deploy/mysql/init/02-seed-stock_dict.sql").read_text(encoding="utf8")
        records = re.findall("\\('(\\d{6})', '([^']+)', '([^']+)', '([^']+)', '([^']+)'\\)", info)
        assert len(records) == 32
        db.execute(
            "CREATE TABLE stock_dict(code TEXT PRIMARY KEY,name TEXT,industry TEXT,board TEXT,list_date TEXT)"
        )
        db.executemany("INSERT INTO stock_dict VALUES(?,?,?,?,?)", records)
        catalog = {"assets": {k: dict(v, rows=[]) for k, v in data["assets"].items()}}
        mapping = {k: v["rows"] for k, v in data["assets"].items()}
        db.executemany(
            "INSERT INTO observations VALUES(?,?,?)",
            ((k, r[0], dump(r)) for k, rs in mapping.items() for r in rs),
        )
        db.executemany(
            "INSERT INTO config VALUES(?,?)",
            [("title", dump(TITLE)), ("catalog", dump(catalog)), ("metrics", read("metrics.json"))],
        )
        db.execute("INSERT INTO model_registry VALUES(?, 'model.json',60,'1,5,10')", ("ST-60",))
        db.executemany(
            "INSERT INTO experiment_record VALUES(?,?)",
            [(m["h"], dump(m)) for m in json.loads(read("metrics.json"))["metrics"]],
        )
        with gzip.open(HERE / "test.csv.gz", "rt", encoding="utf8") as f:
            db.executemany(
                "INSERT INTO test_predictions VALUES(?,?,?)",
                ((r["code"], r["date"], dump(r)) for r in csv.DictReader(f)),
            )
        export_evaluation(db)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    scratch.replace(target)


def main():
    import sys

    service = DEST / "service"
    service.mkdir(parents=True, exist_ok=True)
    data = json.loads(read("quotes.json"))
    if "--ui" not in sys.argv:
        database(data)
    shutil.copy(HERE / "model.json", service)
    (service / "server.cjs").write_text(read("engine.js") + "\n" + read("server.cjs"), encoding="utf8")
    (service / "model-worker.cjs").write_text(
        "\n".join(read(n) for n in ["features.js", "inference.js", "worker.cjs"]), encoding="utf8"
    )
    for server in [True, False]:
        scripts = [
            (LIB / "dist/echarts.min.js").read_text(encoding="utf8"),
            "const SERVER=" + dump(server) + ";",
        ]
        if not server:
            scripts.extend(
                [
                    "const DATA=" + dump(data) + ";const MODEL=" + read("model.json") + ";",
                    *(read(n + ".js") for n in ["features", "inference", "engine"]),
                ]
            )
        scripts.extend(read(n + ".js") for n in ["ui", "market", "forecast", "app"])
        html = (
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data: blob:; connect-src '
            + ("'self'" if server else "'none'")
            + ';">\n<title>'
            + TITLE
            + "</title><style>"
            + read("style.css")
            + '</style></head><body>\n<div id="app"></div><dialog id="panel"></dialog><div role="status" id="toast"></div>\n<noscript>请启用浏览器的 JavaScript。</noscript>'
        )
        for s in scripts:
            html += "<script>" + s.replace("</script", "<\\/script") + "</script>"
        html += "</body></html>"
        out = service / "client.html" if server else DEST / "打开系统.html"
        out.write_text(html, encoding="utf8")
    for f in (HERE / "launchers").iterdir():
        if f.is_file():
            shutil.copy2(f, DEST / f.name)
    print(TITLE, DEST)


if __name__ == "__main__":
    main()
