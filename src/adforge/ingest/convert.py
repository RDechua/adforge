"""Convert raw JSON-lines files to typed Parquet with DuckDB.

Per category:
  1. Metadata: declared columns, validated, written to Parquet.
  2. Reviews: only for products that pass a cheap pre-filter, top N per product by
     helpful votes, contact details scrubbed, validated, written to Parquet.
Rows that fail validation go to a quarantine Parquet file with a reason, and the
run fails when more than max_quarantine_share of a file's rows are quarantined.
Parquet is written to a temp path and renamed, so a crash never leaves a
half-written file that looks finished.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd
import pandera.pandas as pa

from adforge.ingest.scrub import scrub_sql

META_COLUMNS = {
    "parent_asin": "VARCHAR",
    "main_category": "VARCHAR",
    "title": "VARCHAR",
    "average_rating": "DOUBLE",
    "rating_number": "BIGINT",
    "features": "VARCHAR[]",
    "description": "VARCHAR[]",
    "price": "VARCHAR",
    "store": "VARCHAR",
    "categories": "VARCHAR[]",
    "details": "JSON",
}
REVIEW_COLUMNS = {
    "parent_asin": "VARCHAR",
    "rating": "DOUBLE",
    "title": "VARCHAR",
    "text": "VARCHAR",
    "helpful_vote": "BIGINT",
    "verified_purchase": "BOOLEAN",
    "timestamp": "BIGINT",
}

META_SCHEMA = pa.DataFrameSchema(
    {
        "parent_asin": pa.Column(nullable=False),
        "average_rating": pa.Column(nullable=True, checks=pa.Check.in_range(0, 5)),
        "rating_number": pa.Column(nullable=True, checks=pa.Check.ge(0)),
    }
)
REVIEW_SCHEMA = pa.DataFrameSchema(
    {
        "parent_asin": pa.Column(nullable=False),
        "rating": pa.Column(nullable=False, checks=pa.Check.in_range(1, 5)),
        "helpful_vote": pa.Column(nullable=False, checks=pa.Check.ge(0)),
    }
)


class QuarantineError(RuntimeError):
    pass


@dataclass
class ConvertResult:
    category: str
    kind: str
    rows_in: int
    rows_validated: int
    rows_quarantined: int
    rows_out: int
    parquet_path: Path


def columns_sql(columns: dict[str, str]) -> str:
    return "{" + ", ".join(f"'{name}': '{dtype}'" for name, dtype in columns.items()) + "}"


def failed_rows(df: pd.DataFrame, schema: pa.DataFrameSchema) -> pd.DataFrame:
    """Rows of df that fail the schema, as (row_id, reason). df must have a row_id column."""
    try:
        schema.validate(df, lazy=True)
    except pa.errors.SchemaErrors as err:
        cases = err.failure_cases
        if cases["index"].isna().any():
            raise  # a whole-column problem (missing column, wrong type), not bad rows
        cases = cases.assign(reason=cases["column"].astype(str) + ": " + cases["check"].astype(str))
        reasons = cases.groupby("index")["reason"].agg(lambda r: "; ".join(sorted(set(r))))
        return pd.DataFrame(
            {"row_id": df.loc[reasons.index, "row_id"].to_numpy(), "reason": reasons.to_numpy()}
        )
    return pd.DataFrame({"row_id": pd.Series(dtype="int64"), "reason": pd.Series(dtype="str")})


def write_split(
    con: duckdb.DuckDBPyConnection,
    table: str,
    schema: pa.DataFrameSchema,
    out_path: Path,
    quarantine_path: Path,
    max_share: float,
) -> tuple[int, int]:
    """Validate `table`, write good rows to out_path and bad rows to quarantine_path."""
    checked = list(schema.columns)
    sample = con.execute(f"select row_id, {', '.join(checked)} from {table}").df()
    bad = failed_rows(sample, schema)
    con.register("bad_rows", bad)
    n_total = len(sample)
    n_bad = len(bad)

    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"copy (select t.* exclude (row_id), b.reason from {table} t join bad_rows b using (row_id)) "
        f"to '{quarantine_path}' (format parquet)"
    )
    if n_total and n_bad / n_total > max_share:
        raise QuarantineError(
            f"{table}: {n_bad} of {n_total} rows quarantined ({n_bad / n_total:.2%}), see {quarantine_path}"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".parquet.tmp")
    con.execute(
        f"copy (select * exclude (row_id) from {table} anti join bad_rows using (row_id) order by row_id) "
        f"to '{tmp}' (format parquet)"
    )
    tmp.replace(out_path)
    con.unregister("bad_rows")
    return n_total, n_bad


def convert_category(
    category: str,
    meta_raw: Path,
    reviews_raw: Path,
    parquet_dir: Path,
    quarantine_dir: Path,
    ingest_cfg: dict,
) -> list[ConvertResult]:
    con = duckdb.connect()
    part = f"category={category}/part-0.parquet"
    max_share = ingest_cfg["max_quarantine_share"]

    con.execute(
        f"""
        create temp table meta as
        select row_number() over () as row_id, *, '{category}' as category
        from read_json('{meta_raw}', format = 'newline_delimited', columns = {columns_sql(META_COLUMNS)})
        """
    )
    meta_in = con.execute("select count(*) from meta").fetchall()[0][0]
    _, meta_bad = write_split(
        con, "meta", META_SCHEMA, parquet_dir / "meta" / part, quarantine_dir / "meta" / part, max_share
    )

    # Pass 1: products worth reading reviews for. Pass 2: their most helpful reviews.
    con.execute(
        f"""
        create temp table candidates as
        select distinct parent_asin from meta
        where parent_asin is not null
          and nullif(trim(title), '') is not null
          and len(features) >= {int(ingest_cfg["min_features"])}
          and rating_number >= {int(ingest_cfg["min_rating_number"])}
        """
    )
    reviews_in = con.execute(
        f"select count(*) from read_json('{reviews_raw}', format = 'newline_delimited', "
        f"columns = {columns_sql(REVIEW_COLUMNS)})"
    ).fetchall()[0][0]
    con.execute(
        f"""
        create temp table reviews as
        select
            row_number() over (order by r.parent_asin, r.helpful_vote desc, r.timestamp desc) as row_id,
            r.parent_asin,
            r.rating,
            {scrub_sql("r.title")} as title,
            {scrub_sql("r.text")} as text,
            r.helpful_vote,
            r.verified_purchase,
            r.timestamp,
            '{category}' as category
        from read_json(
            '{reviews_raw}', format = 'newline_delimited', columns = {columns_sql(REVIEW_COLUMNS)}
        ) r
        semi join candidates c on r.parent_asin = c.parent_asin
        qualify row_number() over (
            partition by r.parent_asin order by r.helpful_vote desc, r.timestamp desc
        ) <= {int(ingest_cfg["reviews_per_product"])}
        """
    )
    reviews_selected, reviews_bad = write_split(
        con,
        "reviews",
        REVIEW_SCHEMA,
        parquet_dir / "reviews" / part,
        quarantine_dir / "reviews" / part,
        max_share,
    )
    con.close()
    return [
        ConvertResult(
            category, "meta", meta_in, meta_in, meta_bad, meta_in - meta_bad, parquet_dir / "meta" / part
        ),
        ConvertResult(
            category,
            "reviews",
            reviews_in,
            reviews_selected,
            reviews_bad,
            reviews_selected - reviews_bad,
            parquet_dir / "reviews" / part,
        ),
    ]
