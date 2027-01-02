"""Streaming PGN Opening Database & Commentary Indexer (SQLite, constant RAM).

Compiles small or massive `.pgn` databases into a fast local SQLite opening book
(`user_profiles/opening_db.sqlite`) indexed by normalized FEN position key.

Stores for each opening position (up to `max_plies`, default 56 / move 28):
- Move frequency (`games`), White/Draw/Black outcomes
- Average player Elo (when present in headers)
- ECO code & Opening name
- Real human PGN commentary (`{ ... }`) when present in annotated games!

Usage:
    python3 opening_db.py path/to/games.pgn
    python3 opening_db.py folder_of_pgns/ --max-games 50000 --max-plies 30
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import chess
import chess.pgn

logging.getLogger("chess.pgn").setLevel(logging.CRITICAL)

DEFAULT_DB_PATH = Path("user_profiles") / "opening_db.sqlite"

# Persistent read-only SQLite handles per thread + small LRU cache for instant lookups
_THREAD_LOCAL = threading.local()
_LOOKUP_CACHE: "OrderedDict[tuple[str, str, int, int], dict[str, Any] | None]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 1024


def _get_ro_conn(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        return None
    try:
        mtime = db_path.stat().st_mtime_ns
    except OSError:
        return None
    conns: dict[str, tuple[int, sqlite3.Connection]] = getattr(_THREAD_LOCAL, "ro_conns", {})
    key = str(db_path.resolve())
    cached = conns.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    if cached:
        try:
            cached[1].close()
        except sqlite3.Error:
            pass
    try:
        conn = sqlite3.connect(f"file:{key}?mode=ro", uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA cache_size = -8000;")
        conn.execute("PRAGMA mmap_size = 67108864;")
        conns[key] = (mtime, conn)
        _THREAD_LOCAL.ro_conns = conns
        return conn
    except sqlite3.Error:
        return None


def position_key(board: chess.Board) -> str:
    """Compact transposition-aware key: piece placement + side to move + castling rights."""
    parts = board.fen().split(" ")
    return f"{parts[0]} {parts[1]} {parts[2]}"


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS opening_moves (
            pos_key TEXT NOT NULL,
            uci TEXT NOT NULL,
            san TEXT NOT NULL,
            games INTEGER NOT NULL DEFAULT 0,
            white_wins INTEGER NOT NULL DEFAULT 0,
            draws INTEGER NOT NULL DEFAULT 0,
            black_wins INTEGER NOT NULL DEFAULT 0,
            elo_sum INTEGER NOT NULL DEFAULT 0,
            elo_count INTEGER NOT NULL DEFAULT 0,
            eco TEXT DEFAULT '',
            opening TEXT DEFAULT '',
            comment TEXT DEFAULT '',
            PRIMARY KEY (pos_key, uci)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_opening_pos ON opening_moves(pos_key)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS db_meta (
            k TEXT PRIMARY KEY,
            v TEXT NOT NULL
        )
        """
    )


def _clean_comment(raw: str) -> str:
    """Strip Lichess/ChessBase tags and markup artifacts, returning crisp coaching prose."""
    if not raw:
        return ""
    import re

    txt = re.sub(r"\[%[^\]]*\]", "", raw)
    txt = re.sub(r"@@(?:Start|End)Bracket@@", " ", txt)
    txt = txt.replace("[#]", " ").replace("[!]", " ")
    txt = " ".join(txt.split()).strip()
    return txt[:320] if len(txt) >= 12 else ""


def build_opening_db(
    pgn_inputs: list[Path],
    db_path: Path = DEFAULT_DB_PATH,
    max_games: int = 50_000,
    max_plies: int = 56,
    min_elo: int = 0,
) -> dict[str, int]:
    """Stream one or more PGN files into an indexed SQLite opening & commentary database."""
    files: list[Path] = []
    for p in pgn_inputs:
        if p.is_dir():
            files.extend(sorted(p.rglob("*.pgn")))
        elif p.is_file():
            files.append(p)
    if not files:
        raise FileNotFoundError("No .pgn files found in provided path(s).")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    _init_db(conn)

    # Flush in batches for high throughput with low RAM
    cache: dict[tuple[str, str], list[Any]] = {}
    games_indexed = 0
    comments_indexed = 0

    def _flush() -> None:
        if not cache:
            return
        rows = [
            (pos_k, uci, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9])
            for (pos_k, uci), v in cache.items()
        ]
        conn.executemany(
            """
            INSERT INTO opening_moves (
                pos_key, uci, san, games, white_wins, draws, black_wins,
                elo_sum, elo_count, eco, opening, comment
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(pos_key, uci) DO UPDATE SET
                games = games + excluded.games,
                white_wins = white_wins + excluded.white_wins,
                draws = draws + excluded.draws,
                black_wins = black_wins + excluded.black_wins,
                elo_sum = elo_sum + excluded.elo_sum,
                elo_count = elo_count + excluded.elo_count,
                eco = CASE WHEN opening_moves.eco = '' THEN excluded.eco ELSE opening_moves.eco END,
                opening = CASE WHEN opening_moves.opening = '' THEN excluded.opening ELSE opening_moves.opening END,
                comment = CASE WHEN length(excluded.comment) > length(opening_moves.comment) THEN excluded.comment ELSE opening_moves.comment END
            """,
            rows,
        )
        conn.commit()
        cache.clear()

    try:
        for fp in files:
            if games_indexed >= max_games:
                break
            try:
                with fp.open("r", encoding="utf-8", errors="ignore") as handle:
                    while games_indexed < max_games:
                        try:
                            game = chess.pgn.read_game(handle)
                        except Exception:
                            break
                        if game is None:
                            break
                        variant = (game.headers.get("Variant") or "Standard").lower()
                        if variant not in ("standard", ""):
                            continue

                        try:
                            w_elo = int(game.headers.get("WhiteElo") or 0)
                        except ValueError:
                            w_elo = 0
                        try:
                            b_elo = int(game.headers.get("BlackElo") or 0)
                        except ValueError:
                            b_elo = 0
                        avg_elo = 0
                        if w_elo and b_elo:
                            avg_elo = (w_elo + b_elo) // 2
                        elif w_elo or b_elo:
                            avg_elo = w_elo or b_elo
                        if min_elo > 0 and avg_elo and avg_elo < min_elo:
                            continue

                        result = (game.headers.get("Result") or "*").strip()
                        ww = 1 if result == "1-0" else 0
                        dr = 1 if result == "1/2-1/2" else 0
                        bw = 1 if result == "0-1" else 0
                        eco = (game.headers.get("ECO") or "").strip()[:8]
                        opening = (game.headers.get("Opening") or "").strip()[:120]

                        board = game.board()
                        node: chess.pgn.GameNode | None = game
                        ply = 0
                        try:
                            while node is not None and ply < max_plies:
                                next_node = node.variation(0) if node.variations else None
                                if next_node is None or next_node.move is None:
                                    break
                                move = next_node.move
                                if move not in board.legal_moves:
                                    break
                                pos_k = position_key(board)
                                uci = move.uci()
                                san = board.san(move)
                                comment = _clean_comment(next_node.comment or "")
                                if comment:
                                    comments_indexed += 1

                                slot = cache.get((pos_k, uci))
                                if slot is None:
                                    cache[(pos_k, uci)] = [
                                        san, 1, ww, dr, bw,
                                        avg_elo if avg_elo else 0,
                                        1 if avg_elo else 0,
                                        eco, opening, comment,
                                    ]
                                else:
                                    slot[1] += 1
                                    slot[2] += ww
                                    slot[3] += dr
                                    slot[4] += bw
                                    if avg_elo:
                                        slot[5] += avg_elo
                                        slot[6] += 1
                                    if not slot[7] and eco:
                                        slot[7] = eco
                                    if not slot[8] and opening:
                                        slot[8] = opening
                                    if len(comment) > len(slot[9]):
                                        slot[9] = comment

                                board.push(move)
                                node = next_node
                                ply += 1
                        except Exception:
                            continue

                        games_indexed += 1
                        if len(cache) >= 40_000:
                            _flush()
                        if games_indexed % 5000 == 0:
                            print(f"[INFO] Indexed {games_indexed} games ({comments_indexed} comments)...", flush=True)
            except OSError:
                continue

        _flush()
        total_positions = conn.execute("SELECT COUNT(DISTINCT pos_key) FROM opening_moves").fetchone()[0]
        total_entries = conn.execute("SELECT COUNT(*) FROM opening_moves").fetchone()[0]
        conn.executemany(
            "INSERT OR REPLACE INTO db_meta (k, v) VALUES (?, ?)",
            [
                ("games_indexed", str(games_indexed)),
                ("positions", str(total_positions)),
                ("entries", str(total_entries)),
                ("comments_indexed", str(comments_indexed)),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "games_indexed": games_indexed,
        "positions": int(total_positions),
        "entries": int(total_entries),
        "comments_indexed": comments_indexed,
    }


def get_opening_db_stats(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return quick metadata about the local opening DB (or available=False)."""
    if not db_path.exists():
        return {"available": False, "positions": 0, "games_indexed": 0, "comments_indexed": 0}
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            rows = dict(conn.execute("SELECT k, v FROM db_meta").fetchall())
            return {
                "available": True,
                "path": str(db_path),
                "games_indexed": int(rows.get("games_indexed", 0)),
                "positions": int(rows.get("positions", 0)),
                "entries": int(rows.get("entries", 0)),
                "comments_indexed": int(rows.get("comments_indexed", 0)),
            }
        finally:
            conn.close()
    except sqlite3.Error:
        return {"available": False, "positions": 0, "games_indexed": 0, "comments_indexed": 0}


def lookup_opening_position(
    board: chess.Board,
    db_path: Path = DEFAULT_DB_PATH,
    limit: int = 6,
) -> dict[str, Any] | None:
    """Instant cached O(1) lookup of theory moves, W/D/L %, ECO, and human PGN comments."""
    if not db_path.exists() or board.fullmove_number > 30:
        return None
    try:
        mtime = db_path.stat().st_mtime_ns
    except OSError:
        return None
    pos_k = position_key(board)
    cache_key = (str(db_path), pos_k, mtime, limit)
    with _CACHE_LOCK:
        if cache_key in _LOOKUP_CACHE:
            _LOOKUP_CACHE.move_to_end(cache_key)
            return _LOOKUP_CACHE[cache_key]

    conn = _get_ro_conn(db_path)
    if conn is None:
        return None
    try:
        rows = conn.execute(
            """
            SELECT uci, san, games, white_wins, draws, black_wins, elo_sum, elo_count, eco, opening, comment
            FROM opening_moves
            WHERE pos_key = ?
            ORDER BY games DESC
            LIMIT ?
            """,
            (pos_k, limit),
        ).fetchall()
    except sqlite3.Error:
        return None

    result: dict[str, Any] | None
    if not rows:
        result = None
    else:
        total_games = sum(int(r["games"]) for r in rows)
        moves: list[dict[str, Any]] = []
        eco = ""
        opening = ""
        for r in rows:
            g = max(1, int(r["games"]))
            if not eco and r["eco"]:
                eco = r["eco"]
            if not opening and r["opening"]:
                opening = r["opening"]
            avg_elo = int(r["elo_sum"] // r["elo_count"]) if int(r["elo_count"]) > 0 else None
            moves.append(
                {
                    "uci": r["uci"],
                    "san": r["san"],
                    "games": int(r["games"]),
                    "share_pct": round((int(r["games"]) / max(1, total_games)) * 100.0, 1),
                    "white_win_pct": round((int(r["white_wins"]) / g) * 100.0, 1),
                    "draw_pct": round((int(r["draws"]) / g) * 100.0, 1),
                    "black_win_pct": round((int(r["black_wins"]) / g) * 100.0, 1),
                    "avg_elo": avg_elo,
                    "comment": r["comment"] or "",
                }
            )
        result = {
            "total_games": total_games,
            "eco": eco,
            "opening": opening,
            "moves": moves,
        }

    with _CACHE_LOCK:
        _LOOKUP_CACHE[cache_key] = result
        _LOOKUP_CACHE.move_to_end(cache_key)
        while len(_LOOKUP_CACHE) > _CACHE_MAX:
            _LOOKUP_CACHE.popitem(last=False)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile PGN database into SQLite opening book with comments.")
    parser.add_argument("inputs", nargs="+", help="PGN file(s) or directory containing .pgn files")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Output SQLite DB path")
    parser.add_argument("--max-games", type=int, default=50_000, help="Max games to index")
    parser.add_argument("--max-plies", type=int, default=56, help="Max plies per game (56 = 28 moves)")
    parser.add_argument("--min-elo", type=int, default=0, help="Optional minimum average Elo filter")
    args = parser.parse_args()

    stats = build_opening_db(
        pgn_inputs=[Path(p) for p in args.inputs],
        db_path=Path(args.db),
        max_games=args.max_games,
        max_plies=args.max_plies,
        min_elo=args.min_elo,
    )
    print(f"[OK] Opening DB built at {args.db}: {stats}")


if __name__ == "__main__":
    sys.exit(main() or 0)
