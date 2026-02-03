#!/usr/bin/env python3
"""
Identify poorly performing PostgreSQL queries via pg_stat_statements.

Prerequisites:
- pg_stat_statements extension enabled in the cluster.
- A user with access to pg_stat_statements.

Usage:
  python monitor_postgres_slow_queries.py \
    --host <host> --port 5432 --dbname <db> --user <user> --password <pass> \
    --min-mean-ms 200 --limit 20

Alternatively, use a libpq-style DSN:
  python monitor_postgres_slow_queries.py --dsn "host=... dbname=... user=..."
"""

from __future__ import annotations

import argparse
import os
from typing import Iterable, List, Mapping

import psycopg2
import psycopg2.extras

DEFAULT_LIMIT = 20
DEFAULT_MIN_MEAN_MS = 200.0


def build_dsn(args: argparse.Namespace) -> str:
    if args.dsn:
        return args.dsn

    parts = {
        "host": args.host or os.getenv("PGHOST"),
        "port": args.port or os.getenv("PGPORT"),
        "dbname": args.dbname or os.getenv("PGDATABASE"),
        "user": args.user or os.getenv("PGUSER"),
        "password": args.password or os.getenv("PGPASSWORD"),
        "sslmode": args.sslmode or os.getenv("PGSSLMODE"),
    }
    missing = [key for key, value in parts.items() if key != "sslmode" and not value]
    if missing:
        raise SystemExit(
            "Missing connection fields: "
            + ", ".join(missing)
            + ". Provide CLI args, PG* env vars, or --dsn."
        )

    return " ".join(f"{key}={value}" for key, value in parts.items() if value)


def fetch_slowest_queries(
    conn, min_mean_ms: float, limit: int
) -> List[Mapping[str, object]]:
    sql = """
        SELECT
            query,
            calls,
            total_time,
            mean_time,
            rows,
            shared_blks_hit,
            shared_blks_read,
            temp_blks_written,
            temp_blks_read
        FROM pg_stat_statements
        WHERE mean_time >= %s
        ORDER BY mean_time DESC
        LIMIT %s;
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, (min_mean_ms, limit))
        return cur.fetchall()


def print_results(rows: Iterable[Mapping[str, object]]) -> None:
    rows = list(rows)
    if not rows:
        print("No queries found matching the threshold.")
        return

    print("Poorly performing queries (sorted by mean_time):")
    for idx, row in enumerate(rows, start=1):
        print("\n=== #{idx} ===".format(idx=idx))
        print("mean_time_ms : {0:.2f}".format(row["mean_time"]))
        print("total_time_ms: {0:.2f}".format(row["total_time"]))
        print("calls         : {0}".format(row["calls"]))
        print("rows          : {0}".format(row["rows"]))
        print("blks_hit/read : {0}/{1}".format(row["shared_blks_hit"], row["shared_blks_read"]))
        print(
            "temp_blks r/w: {0}/{1}".format(
                row["temp_blks_read"], row["temp_blks_written"]
            )
        )
        print("query:\n{0}".format(row["query"]))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report poorly performing PostgreSQL queries using pg_stat_statements."
    )
    parser.add_argument("--dsn", help="libpq connection string")
    parser.add_argument("--host", help="database host")
    parser.add_argument("--port", help="database port")
    parser.add_argument("--dbname", help="database name")
    parser.add_argument("--user", help="database user")
    parser.add_argument("--password", help="database password")
    parser.add_argument(
        "--sslmode",
        default="prefer",
        help="SSL mode (disable, allow, prefer, require, verify-ca, verify-full)",
    )
    parser.add_argument(
        "--min-mean-ms",
        type=float,
        default=DEFAULT_MIN_MEAN_MS,
        help=f"minimum mean execution time (ms). Default: {DEFAULT_MIN_MEAN_MS}",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"max rows to return. Default: {DEFAULT_LIMIT}",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    dsn = build_dsn(args)

    with psycopg2.connect(dsn) as conn:
        rows = fetch_slowest_queries(conn, args.min_mean_ms, args.limit)

    print_results(rows)


if __name__ == "__main__":
    main()
