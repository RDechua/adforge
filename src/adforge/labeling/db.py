"""SQLite store for the rating app: the item queue and every submitted label.

Labels are only ever inserted. Nothing updates or deletes them; the analysis
decides which labels to use.
"""

import sqlite3
from pathlib import Path

SCHEMA = """
create table if not exists items (
    item_id text primary key,
    product_id text not null,
    gen_a_id text not null,
    gen_b_id text not null,
    model_a text,
    model_b text,
    kind text not null check (kind in ('eval', 'gold', 'repeat')),
    repeat_of text references items (item_id),
    gold_outcome text check (gold_outcome in ('a', 'b')),
    brief_text text not null,
    ad_a text not null,
    ad_b text not null,
    left_is_a integer not null,
    queue_pos integer not null,
    check (gen_a_id < gen_b_id)
);
create table if not exists labels (
    label_id integer primary key autoincrement,
    item_id text not null references items (item_id),
    pass text not null check (pass in ('pass1', 'pass2')),
    side text not null check (side in ('left', 'right', 'tie')),
    outcome text not null check (outcome in ('a', 'b', 'tie')),
    flag_unsupported_a integer not null,
    flag_unsupported_b integer not null,
    flag_policy_a integer not null,
    flag_policy_b integer not null,
    guideline_version text not null,
    started_at text not null,
    submitted_at text not null,
    duration_ms integer not null,
    gold_correct integer
);
create table if not exists queue_meta (key text primary key, value text not null);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys = on")
    con.executescript(SCHEMA)
    return con


def pass_for(kind: str) -> str:
    return "pass2" if kind == "repeat" else "pass1"


def next_item(con: sqlite3.Connection) -> sqlite3.Row | None:
    """The next unlabeled pass-1 item; once pass 1 is complete, the next pass-2 item."""
    query = """
        select i.* from items i
        where i.kind in ({kinds})
          and not exists (select 1 from labels l where l.item_id = i.item_id and l.pass = ?)
        order by i.queue_pos limit 1
    """
    row = con.execute(query.format(kinds="'eval', 'gold'"), ["pass1"]).fetchone()
    if row is None:
        row = con.execute(query.format(kinds="'repeat'"), ["pass2"]).fetchone()
    return row


def progress(con: sqlite3.Connection) -> dict:
    total1 = con.execute("select count(*) from items where kind in ('eval', 'gold')").fetchone()[0]
    total2 = con.execute("select count(*) from items where kind = 'repeat'").fetchone()[0]
    done1 = con.execute("select count(distinct item_id) from labels where pass = 'pass1'").fetchone()[0]
    done2 = con.execute("select count(distinct item_id) from labels where pass = 'pass2'").fetchone()[0]
    return {"pass1_done": done1, "pass1_total": total1, "pass2_done": done2, "pass2_total": total2}
