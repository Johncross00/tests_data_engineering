import sys
import time

import psycopg2


def connecter(cfg, essais: int = 30):
    dernier = None
    for numero in range(1, essais + 1):
        try:
            return psycopg2.connect(
                host=cfg.POSTGRES_HOST,
                port=cfg.POSTGRES_PORT,
                user=cfg.POSTGRES_USER,
                password=cfg.POSTGRES_PASSWORD,
                dbname=cfg.POSTGRES_DB,
                options="-c timezone=UTC",
            )
        except psycopg2.OperationalError as exc:
            dernier = exc
            if numero == 1 or numero % 5 == 0:
                print(f"PostgreSQL pas encore prêt ({numero}/{essais})", file=sys.stderr)
            time.sleep(1)
    print(f"PostgreSQL injoignable : {dernier}", file=sys.stderr)
    raise SystemExit(1)
