"""Build the rating queue: eval pairs, hidden gold pairs, and blind repeats.

- Eval: one item per eval product, model A's variant 0 against model B's variant 0,
  taken from the first GPU in gpu_preference that has successful runs for both models.
- Gold: each flawed canary against the clean canary for the same brief.
- Eval and gold are shuffled together with a fixed seed; left/right is random per item.
- Repeats: n_repeats eval items again with sides swapped, queued after pass 1.

    uv run python -m adforge.labeling.queue
"""

import argparse
import json
import random
import sys

import duckdb

from adforge import config
from adforge.ids import md5_id
from adforge.labeling.db import connect
from adforge.pairs import eval_pairs, gold_pairs
from adforge.settings import get_settings


def build(force: bool = False) -> dict:
    settings = get_settings()
    cfg = config.load("labeling")
    db = connect(settings.data_dir / "labels.sqlite")
    if db.execute("select count(*) from labels").fetchone()[0]:
        raise SystemExit("labels already exist; the queue is frozen")
    if db.execute("select count(*) from items").fetchone()[0] and not force:
        raise SystemExit("queue already built; pass --force to rebuild it (no labels exist yet)")
    db.execute("delete from items")
    db.execute("delete from queue_meta")

    con = duckdb.connect()
    evals, meta = eval_pairs(con)
    pass1 = evals + gold_pairs(con)
    rng = random.Random(cfg["seed"])
    rng.shuffle(pass1)
    for pos, item in enumerate(pass1):
        item["item_id"] = md5_id("label_v1", item["kind"], item["gen_a_id"], item["gen_b_id"])[:16]
        item["left_is_a"] = rng.random() < 0.5
        item["queue_pos"] = pos
        item["repeat_of"] = None
    eval_only = sorted((i for i in pass1 if i["kind"] == "eval"), key=lambda i: i["item_id"])
    repeats = []
    for pos, original in enumerate(rng.sample(eval_only, cfg["n_repeats"]), start=len(pass1)):
        repeats.append(
            dict(
                original,
                item_id=md5_id("label_v1", "repeat", original["item_id"])[:16],
                kind="repeat",
                repeat_of=original["item_id"],
                left_is_a=not original["left_is_a"],
                queue_pos=pos,
            )
        )
    columns = [
        "item_id", "product_id", "gen_a_id", "gen_b_id", "model_a", "model_b", "kind", "repeat_of",
        "gold_outcome", "brief_text", "ad_a", "ad_b", "left_is_a", "queue_pos",
    ]  # fmt: skip
    for item in pass1 + repeats:
        values = [json.dumps(item[c]) if c in ("ad_a", "ad_b") else item.get(c) for c in columns]
        db.execute(f"insert into items ({', '.join(columns)}) values ({', '.join('?' * len(columns))})", values)
    stored = {"eval_gpu": meta["eval_gpu"], "eval_runs": json.dumps(meta["eval_runs"]), "seed": str(cfg["seed"])}
    db.executemany("insert into queue_meta values (?, ?)", stored.items())
    db.commit()
    summary = {
        "eval": len(eval_only),
        "gold": len(pass1) - len(eval_only),
        "repeat": len(repeats),
        "eval_gpu": meta["eval_gpu"],
        "eval_runs": meta["eval_runs"],
    }
    print(f"queue built: {summary}")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="rebuild the queue when no labels exist yet")
    build(force=ap.parse_args().force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
