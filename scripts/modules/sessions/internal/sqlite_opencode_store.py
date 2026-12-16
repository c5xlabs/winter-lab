"""`IOpencodeStore` over OpenCode's SQLite database."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from core.values import json_object
from modules.sessions.opencode_store import IOpencodeStore, SessionTokens

KINDS = ("input", "output", "reasoning", "cache_read", "cache_write")
PACKED = ("data", "model", "metadata", "permission", "summary_diffs", "revert")  # columns that hold JSON text
TREE = (
    "with recursive t(id, depth) as (select ?, 0 union select s.id, t.depth + 1 from session_v2 s "
    "join t on s.parent_id = t.id) "
)


class SqliteOpencodeStore:
    """Reads OpenCode's database, read-only."""

    def __init__(self, database: Path) -> None:
        self._database = database

    def tokens(self, session_id: str) -> list[SessionTokens]:
        columns = ", ".join(f"s.tokens_{kind}" for kind in KINDS)
        with closing(self._open()) as db:
            rows = db.execute(
                TREE + f"select s.model, {columns} from session_v2 s join t using (id)", (session_id,)
            ).fetchall()
        out = []
        for raw, *counts in rows:
            model = json.loads(raw or "{}")
            out.append(
                SessionTokens(f"{model.get('providerID')}/{model.get('id')}", dict(zip(KINDS, counts, strict=True)))
            )
        return out

    def export(self, session_id: str) -> str:
        with closing(self._open()) as db:
            db.row_factory = sqlite3.Row
            lines = [json.dumps({"table": table, "row": _unpacked(row)}) for table, row in _tree(db, session_id)]
        return "\n".join(lines) + ("\n" if lines else "")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{self._database}?mode=ro", uri=True)


def _tree(db: sqlite3.Connection, top: str) -> Iterator[tuple[str, sqlite3.Row]]:
    sessions = db.execute(
        TREE + "select s.*, t.depth from session_v2 s join t using (id) order by t.depth, s.time_created", (top,)
    ).fetchall()
    for session in sessions:
        mine = (session["id"],)
        yield "session", session
        for row in db.execute("select * from session_message where session_id = ? order by seq", mine):
            yield "message", row
        for row in db.execute(
            "select p.* from session_part p join session_message m on m.id = p.message_id "
            "where p.session_id = ? order by m.seq, p.ordinal",
            mine,
        ):
            yield "part", row


def _unpacked(row: sqlite3.Row) -> dict:
    out = dict(row)
    for key in PACKED:
        if isinstance(out.get(key), str) and (parsed := json_object(out[key])) is not None:
            out[key] = parsed
    return out


def _conforms_opencode_store(x: SqliteOpencodeStore) -> IOpencodeStore:
    return x
