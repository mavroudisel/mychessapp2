"""International-practice personalized chess bot trainer & Stockfish profiler.

Builds a compact, zero-PyTorch personalized profile directly from a player's
Lichess games or selected PGNs:
- Exponential recency decay weighting (newer games count more than old ones)
- Outcome-aware move weighting (favors clean/won positions without distorting style)
- Separate White & Black opening repertoires with W/D/L percentages
- Detailed Stockfish-based evaluation:
    * Average Centipawn Loss (ACPL)
    * Win%-based Accuracy %
    * Move-quality distribution (best / excellent / good / inaccuracy / mistake / blunder)
    * Estimated Playing Strength (Elo)
    * Strategic Archetype & tailored Greek coaching recommendations

Designed to run safely inside low-RAM production servers (Render Free 512MB RAM).
"""

from __future__ import annotations

import io
import json
import logging
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chess
import chess.engine
import chess.pgn
import requests

logger = logging.getLogger("player_style")

LICHESS_API = "https://lichess.org"
PROFILES_DIR = Path("user_profiles")
MAX_BOOK_PLIES = 56
RECENCY_HALF_LIFE_GAMES = 45.0


def _safe_filename(username: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", username.strip().lower()) or "guest"


def position_key(board: chess.Board) -> str:
    """Compact transposition-aware key: piece placement + side to move."""
    parts = board.fen().split(" ")
    return f"{parts[0]} {parts[1]}"


def profile_path(username: str, base_dir: Path = PROFILES_DIR) -> Path:
    return base_dir / f"{_safe_filename(username)}.json"


def save_user_profile(profile: dict[str, Any], base_dir: Path = PROFILES_DIR) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    path = profile_path(profile["username"], base_dir)
    path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
    return path


def load_user_profile(username: str, base_dir: Path = PROFILES_DIR) -> dict[str, Any] | None:
    if not username:
        return None
    path = profile_path(username, base_dir)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Failed to load user profile %s: %s", path, exc)
        return None


def _win_percent(cp: int) -> float:
    clamped = max(-1000, min(1000, cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * clamped)) - 1.0)


def _move_accuracy(win_before: float, win_after: float) -> float:
    drop = max(0.0, win_before - win_after)
    val = 103.1668 * math.exp(-0.04354 * drop) - 3.1669
    return max(0.0, min(100.0, val))


def estimate_elo_from_acpl(acpl: float, accuracy: float) -> int:
    """Approximate playing strength (Elo) from Stockfish ACPL & Win%-accuracy.

    Calibrated conservatively against Lichess Rapid/Classical distributions.
    """
    # Empirical curve: ACPL 15->~2200, 35->~1850, 60->~1550, 100->~1200, 150->~900
    elo_from_acpl = 2650.0 * math.exp(-0.0085 * max(0.0, acpl))
    elo_from_acc = 450.0 + (max(0.0, min(100.0, accuracy)) * 21.0)
    blended = (elo_from_acpl * 0.65) + (elo_from_acc * 0.35)
    return int(round(max(600.0, min(2600.0, blended)) / 25.0) * 25)


def _elo_tier_label(elo: int) -> str:
    if elo >= 2100:
        return "Προχωρημένος / Expert+"
    if elo >= 1800:
        return "Ισχυρός Σύλλογος (Class A)"
    if elo >= 1500:
        return "Ενδιάμεσος+ (Class B/C)"
    if elo >= 1200:
        return "Ενδιάμεσος (Club Casual)"
    if elo >= 950:
        return "Αναπτυσσόμενος (Novice+)"
    return "Αρχάριος (Beginner)"


def _determine_archetype(metrics: dict[str, Any], sf_eval: dict[str, Any] | None) -> dict[str, str]:
    agg = float(metrics.get("aggression_score", 35.0))
    castle = float(metrics.get("castling_rate", 0.5))
    cap = float(metrics.get("capture_rate", 0.2))
    avg_plies = float(metrics.get("avg_game_plies", 60.0))
    blunder_rate = float((sf_eval or {}).get("blunder_rate", 0.08))

    if agg >= 58 and cap >= 0.26:
        return {
            "name": "Επιθετικός Τακτικός",
            "emoji": "⚔️",
            "summary": "Επιδιώκει ενεργές γραμμές, γρήγορη πρωτοβουλία και τακτικές συγκρούσεις.",
        }
    if castle >= 0.72 and blunder_rate <= 0.07 and agg < 52:
        return {
            "name": "Στερεός Θεσιακός",
            "emoji": "🛡️",
            "summary": "Δίνει προτεραιότητα στην ασφάλεια βασιλιά, τη σταθερή δομή και τον περιορισμό λαθών.",
        }
    if avg_plies >= 76:
        return {
            "name": "Μαχητής Φινάλε",
            "emoji": "♟️",
            "summary": "Οδηγεί συχνά τις παρτίδες σε μεγάλα φινάλε με επιμονή και αντοχή.",
        }
    if agg >= 46:
        return {
            "name": "Δυναμικός All-Round",
            "emoji": "🔥",
            "summary": "Συνδυάζει σωστό άνοιγμα με πρόθυμη ανάληψη τακτικού ρίσκου.",
        }
    return {
        "name": "Ισορροπημένος Στρατηγικός",
        "emoji": "⚖️",
        "summary": "Ακολουθεί φυσική ανάπτυξη κομματιών και ισορροπημένο ρυθμό παιχνιδιού.",
    }


def _build_recommendations(
    metrics: dict[str, Any],
    repertoire: dict[str, list[dict[str, Any]]],
    sf_eval: dict[str, Any] | None,
) -> list[str]:
    tips: list[str] = []
    if float(metrics.get("castling_rate", 1.0)) < 0.55:
        tips.append("Αύξησε το έγκαιρο ροκέ (κάτω από 55% στις παρτίδες σου) για καλύτερη ασφάλεια βασιλιά.")
    if sf_eval:
        if float(sf_eval.get("blunder_rate", 0.0)) >= 0.12:
            tips.append("Προτεραιότητα στον έλεγχο απροστάτευτων κομματιών (blunder check πριν την κίνηση).")
        elif float(sf_eval.get("inaccuracy_rate", 0.0)) >= 0.22:
            tips.append("Καλός έλεγχος blunders! Εστίασε στις μικρές ανακρίβειες (?!) στο μέσο της παρτίδας.")
        if float(sf_eval.get("best_rate", 0.0)) >= 0.35:
            tips.append("Υψηλό ποσοστό κορυφαίων κινήσεων Stockfish — εξαιρετική τακτική ακρίβεια!")
        if float(sf_eval.get("acpl", 0.0)) <= 45:
            tips.append("Χαμηλό ACPL (≤ 45 cp): το στυλ σου είναι ήδη πολύ συνεπές για club-level/expert παρτίδες.")

    weak_openings = [
        op for side in ("white", "black") for op in repertoire.get(side, [])
        if op.get("games", 0) >= 2 and op.get("win_pct", 50.0) < 35.0
    ]
    if weak_openings:
        w = weak_openings[0]
        tips.append(f"Ανάπτυξε θεωρία στο «{w['name']}» (χαμηλό win rate {w['win_pct']:.0f}% σε {w['games']} παρτίδες).")

    if not tips:
        tips.append("Σταθερό ρεπερτόριο! Δοκίμασε να εμπλουτίσεις το bot με περισσότερες Rapid/Classical παρτίδες.")
    return tips[:4]


def _format_repertoire(raw: dict[str, dict[str, int]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, st in raw.items():
        g = max(1, st["games"])
        win_pct = round((st["wins"] / g) * 100.0, 1)
        draw_pct = round((st["draws"] / g) * 100.0, 1)
        loss_pct = round((st["losses"] / g) * 100.0, 1)
        items.append(
            {
                "name": name,
                "games": st["games"],
                "wins": st["wins"],
                "draws": st["draws"],
                "losses": st["losses"],
                "win_pct": win_pct,
                "draw_pct": draw_pct,
                "loss_pct": loss_pct,
            }
        )
    items.sort(key=lambda x: (x["games"], x["win_pct"]), reverse=True)
    return items[:6]


def build_profile_from_pgns(
    pgn_texts: list[str],
    username: str,
    learn_both_if_unmatched: bool = False,
    sample_positions_limit: int = 28,
) -> dict[str, Any]:
    """Build a weighted opening/style clone profile from PGN strings.

    Returns the profile dictionary plus an internal `_eval_samples` list (stripped
    before saving JSON) so `evaluate_profile_with_stockfish()` can score exact
    player moves cleanly.
    """
    target_lower = (username or "").strip().lower()
    book_weights: dict[str, dict[str, float]] = {}
    opening_counts: Counter[str] = Counter()
    repertoire_raw: dict[str, dict[str, dict[str, int]]] = {
        "white": defaultdict(lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0}),
        "black": defaultdict(lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0}),
    }

    parsed_games: list[tuple[chess.pgn.Game, bool, bool]] = []
    for pgn_text in pgn_texts:
        if not pgn_text or not pgn_text.strip():
            continue
        stream = io.StringIO(pgn_text)
        while True:
            game = chess.pgn.read_game(stream)
            if game is None:
                break
            variant = (game.headers.get("Variant") or "Standard").lower()
            if variant not in ("standard", ""):
                continue
            white = (game.headers.get("White") or "").lower().strip()
            black = (game.headers.get("Black") or "").lower().strip()
            is_white = bool(target_lower) and white == target_lower
            is_black = bool(target_lower) and black == target_lower
            if not is_white and not is_black:
                if learn_both_if_unmatched:
                    is_white = True
                    is_black = True
                else:
                    continue
            parsed_games.append((game, is_white, is_black))

    games_analyzed = 0
    white_games = 0
    black_games = 0
    total_player_moves = 0
    capture_moves = 0
    check_moves = 0
    castled_games = 0
    early_castle_games = 0
    total_plies = 0
    eval_samples: list[tuple[str, str]] = []  # (fen_before, uci_move)
    puzzle_candidates: list[dict[str, Any]] = []
    seen_pz_keys: set[tuple[str, str]] = set()
    max_puzzle_candidates = 120

    for idx, (game, is_white, is_black) in enumerate(parsed_games):
        games_analyzed += 1
        if is_white:
            white_games += 1
        if is_black:
            black_games += 1

        # Exponential recency decay (newer games assumed earlier in list)
        recency_w = math.exp(-idx / RECENCY_HALF_LIFE_GAMES)
        result_str = (game.headers.get("Result") or "*").strip()
        opening = (game.headers.get("Opening") or "Standard Chess").strip()
        opening_counts[opening] += 1
        white_hdr = (game.headers.get("White") or "White").strip()
        black_hdr = (game.headers.get("Black") or "Black").strip()
        site_hdr = (game.headers.get("Site") or "").strip()
        gid_match = re.search(r"lichess\.org/([a-zA-Z0-9]{8})", site_hdr)
        game_id_hdr = gid_match.group(1) if gid_match else ""

        # Track W/D/L per opening and color
        for side_key, active, win_res, loss_res in (
            ("white", is_white, "1-0", "0-1"),
            ("black", is_black, "0-1", "1-0"),
        ):
            if active:
                slot_op = repertoire_raw[side_key][opening]
                slot_op["games"] += 1
                if result_str == win_res:
                    slot_op["wins"] += 1
                elif result_str == loss_res:
                    slot_op["losses"] += 1
                elif result_str == "1/2-1/2":
                    slot_op["draws"] += 1

        board = game.board()
        player_castled = False
        player_castled_ply = 999
        game_pz_count = 0
        for ply, move in enumerate(game.mainline_moves()):
            total_plies += 1
            mover_is_target = (board.turn == chess.WHITE and is_white) or (
                board.turn == chess.BLACK and is_black
            )
            if mover_is_target:
                total_player_moves += 1
                # Outcome-aware boost: modest +25% for wins, -10% for losses (keeps style authentic)
                outcome_w = 1.0
                if (board.turn == chess.WHITE and result_str == "1-0") or (
                    board.turn == chess.BLACK and result_str == "0-1"
                ):
                    outcome_w = 1.25
                elif (board.turn == chess.WHITE and result_str == "0-1") or (
                    board.turn == chess.BLACK and result_str == "1-0"
                ):
                    outcome_w = 0.9

                if board.is_capture(move):
                    capture_moves += 1
                if board.is_castling(move):
                    player_castled = True
                    player_castled_ply = min(player_castled_ply, ply)
                if board.gives_check(move):
                    check_moves += 1

                if ply < MAX_BOOK_PLIES:
                    key = position_key(board)
                    uci = move.uci()
                    slot = book_weights.setdefault(key, {})
                    slot[uci] = round(slot.get(uci, 0.0) + (recency_w * outcome_w), 3)

                # Sample middlegame/late-opening moves uniformly for Stockfish quality rating
                if len(eval_samples) < sample_positions_limit and ply >= 8 and ply % 5 == 0:
                    eval_samples.append((board.fen(), move.uci()))

                # Collect compact candidates across ALL player moves (max 8 per game for variety)
                if len(puzzle_candidates) < max_puzzle_candidates and game_pz_count < 8 and 4 <= ply <= 110:
                    pk = (board.fen(), move.uci())
                    if pk not in seen_pz_keys:
                        seen_pz_keys.add(pk)
                        opp_name = black_hdr if board.turn == chess.WHITE else white_hdr
                        puzzle_candidates.append(
                            {
                                "fen": board.fen(),
                                "played_uci": move.uci(),
                                "played_san": board.san(move),
                                "move_number": board.fullmove_number,
                                "color": "white" if board.turn == chess.WHITE else "black",
                                "opening": opening[:80],
                                "opponent": opp_name[:40],
                                "game_id": game_id_hdr[:16],
                            }
                        )
                        game_pz_count += 1

            board.push(move)

        if player_castled:
            castled_games += 1
            if player_castled_ply <= 20:
                early_castle_games += 1

    # Cap stored positions for Render Free 512MB RAM
    if len(book_weights) > 6500:
        ranked = sorted(book_weights.items(), key=lambda kv: sum(kv[1].values()), reverse=True)[:6500]
        book_weights = dict(ranked)

    capture_rate = (capture_moves / total_player_moves) if total_player_moves else 0.0
    check_rate = (check_moves / total_player_moves) if total_player_moves else 0.0
    castling_rate = (castled_games / games_analyzed) if games_analyzed else 0.0
    early_castling_rate = (early_castle_games / games_analyzed) if games_analyzed else 0.0
    avg_game_plies = (total_plies / games_analyzed) if games_analyzed else 0.0
    aggression_score = round(min(100.0, (capture_rate * 165.0) + (check_rate * 430.0)), 1)

    repertoire = {
        "white": _format_repertoire(repertoire_raw["white"]),
        "black": _format_repertoire(repertoire_raw["black"]),
    }
    style_metrics = {
        "white_games": white_games,
        "black_games": black_games,
        "castling_rate": round(castling_rate, 2),
        "early_castling_rate": round(early_castling_rate, 2),
        "capture_rate": round(capture_rate, 2),
        "check_rate": round(check_rate, 3),
        "avg_game_plies": round(avg_game_plies, 1),
        "aggression_score": aggression_score,
    }

    archetype = _determine_archetype(style_metrics, None)
    profile: dict[str, Any] = {
        "username": (username or "custom").strip(),
        "games_analyzed": games_analyzed,
        "positions_indexed": len(book_weights),
        "total_player_moves": total_player_moves,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "weighting": "recency_decay + outcome_boost",
        "top_openings": [
            {"name": name, "count": count} for name, count in opening_counts.most_common(6)
        ],
        "repertoire": repertoire,
        "style_metrics": style_metrics,
        "archetype": archetype,
        "stockfish_eval": None,
        "recommendations": _build_recommendations(style_metrics, repertoire, None),
        "opening_book": book_weights,
        "puzzle_candidates": puzzle_candidates,
        "_eval_samples": eval_samples,
    }
    return profile


def evaluate_profile_with_stockfish(
    profile: dict[str, Any],
    engine: chess.engine.SimpleEngine | None = None,
    lock: Any = None,
    time_limit: float = 0.06,
) -> dict[str, Any]:
    """Run Stockfish over sampled player moves to produce ACPL, Accuracy %, Elo & recommendations."""
    samples: list[tuple[str, str]] = profile.pop("_eval_samples", None) or []
    if not samples or engine is None:
        return profile

    losses: list[float] = []
    accuracies: list[float] = []
    cls_counts = {"best": 0, "excellent": 0, "good": 0, "inaccuracy": 0, "mistake": 0, "blunder": 0}

    for fen_before, uci in samples:
        try:
            board = chess.Board(fen_before)
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                continue
            after = board.copy()
            after.push(move)

            def _analyse() -> tuple[int, int, str | None]:
                info_b = engine.analyse(board, chess.engine.Limit(time=time_limit))
                info_a = engine.analyse(after, chess.engine.Limit(time=time_limit))
                cp_b = info_b["score"].pov(board.turn).score(mate_score=1000) or 0
                cp_a = -(info_a["score"].pov(after.turn).score(mate_score=1000) or 0)
                pv = info_b.get("pv") or []
                return int(cp_b), int(cp_a), (pv[0].uci() if pv else None)

            if lock is not None:
                with lock:
                    cp_b, cp_a, best_uci = _analyse()
            else:
                cp_b, cp_a, best_uci = _analyse()

            loss = max(0, cp_b - cp_a)
            losses.append(float(min(loss, 800)))
            accuracies.append(_move_accuracy(_win_percent(cp_b), _win_percent(cp_a)))

            if best_uci == uci or loss <= 10:
                cls_counts["best"] += 1
            elif loss <= 30:
                cls_counts["excellent"] += 1
            elif loss <= 60:
                cls_counts["good"] += 1
            elif loss <= 110:
                cls_counts["inaccuracy"] += 1
            elif loss <= 220:
                cls_counts["mistake"] += 1
            else:
                cls_counts["blunder"] += 1
        except Exception:
            continue

    n = len(losses)
    if n == 0:
        return profile

    acpl = sum(losses) / n
    arith = sum(accuracies) / n
    harm = n / sum(1.0 / max(1.0, v) for v in accuracies)
    acc = (arith + harm) / 2.0
    elo = estimate_elo_from_acpl(acpl, acc)

    confidence = "υψηλή" if n >= 20 else ("μέτρια" if n >= 10 else "χαμηλή")
    sf_eval = {
        "samples_analyzed": n,
        "confidence": confidence,
        "acpl": round(acpl, 1),
        "accuracy": round(acc, 1),
        "estimated_elo": elo,
        "elo_tier": _elo_tier_label(elo),
        "best_rate": round((cls_counts["best"] + cls_counts["excellent"]) / n, 3),
        "inaccuracy_rate": round(cls_counts["inaccuracy"] / n, 3),
        "mistake_rate": round(cls_counts["mistake"] / n, 3),
        "blunder_rate": round(cls_counts["blunder"] / n, 3),
        "counts": cls_counts,
    }
    profile["stockfish_eval"] = sf_eval
    profile["archetype"] = _determine_archetype(profile.get("style_metrics") or {}, sf_eval)
    profile["recommendations"] = _build_recommendations(
        profile.get("style_metrics") or {},
        profile.get("repertoire") or {},
        sf_eval,
    )
    return profile


def merge_profiles(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge a newly trained subset profile into an existing user profile."""
    merged_book: dict[str, dict[str, float]] = {
        k: {u: float(v) for u, v in moves.items()}
        for k, moves in (base.get("opening_book") or {}).items()
    }
    for pos_key, moves in (incoming.get("opening_book") or {}).items():
        slot = merged_book.setdefault(pos_key, {})
        for uci, weight in moves.items():
            slot[uci] = round(slot.get(uci, 0.0) + float(weight), 3)

    op_counts: Counter[str] = Counter()
    for item in (base.get("top_openings") or []) + (incoming.get("top_openings") or []):
        op_counts[item["name"]] += int(item.get("count", 1))

    merged_rep: dict[str, dict[str, dict[str, int]]] = {
        "white": defaultdict(lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0}),
        "black": defaultdict(lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0}),
    }
    for src in (base, incoming):
        rep = src.get("repertoire") or {}
        for side in ("white", "black"):
            for item in rep.get(side, []):
                s = merged_rep[side][item["name"]]
                s["games"] += int(item.get("games", 0))
                s["wins"] += int(item.get("wins", 0))
                s["draws"] += int(item.get("draws", 0))
                s["losses"] += int(item.get("losses", 0))

    g1 = int(base.get("games_analyzed", 0))
    g2 = int(incoming.get("games_analyzed", 0))
    total_g = max(1, g1 + g2)
    m1 = base.get("style_metrics") or {}
    m2 = incoming.get("style_metrics") or {}

    def _wavg(field: str, digits: int = 2) -> float:
        return round(((float(m1.get(field, 0.0)) * g1) + (float(m2.get(field, 0.0)) * g2)) / total_g, digits)

    style_metrics = {
        "white_games": int(m1.get("white_games", 0)) + int(m2.get("white_games", 0)),
        "black_games": int(m1.get("black_games", 0)) + int(m2.get("black_games", 0)),
        "castling_rate": _wavg("castling_rate", 2),
        "early_castling_rate": _wavg("early_castling_rate", 2),
        "capture_rate": _wavg("capture_rate", 2),
        "check_rate": _wavg("check_rate", 3),
        "avg_game_plies": _wavg("avg_game_plies", 1),
        "aggression_score": _wavg("aggression_score", 1),
    }
    repertoire = {
        "white": _format_repertoire(merged_rep["white"]),
        "black": _format_repertoire(merged_rep["black"]),
    }
    sf_eval = incoming.get("stockfish_eval") or base.get("stockfish_eval")

    merged_cands: list[dict[str, Any]] = []
    seen_c: set[tuple[str, str]] = set()
    for src in (incoming, base):
        for c in src.get("puzzle_candidates") or []:
            ck = (str(c.get("fen", "")), str(c.get("played_uci", "")))
            if ck[0] and ck[1] and ck not in seen_c:
                seen_c.add(ck)
                merged_cands.append(c)
            if len(merged_cands) >= 120:
                break

    return {
        "username": incoming.get("username") or base.get("username") or "custom",
        "games_analyzed": g1 + g2,
        "positions_indexed": len(merged_book),
        "total_player_moves": int(base.get("total_player_moves", 0)) + int(incoming.get("total_player_moves", 0)),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "weighting": "recency_decay + outcome_boost",
        "top_openings": [{"name": name, "count": cnt} for name, cnt in op_counts.most_common(6)],
        "repertoire": repertoire,
        "style_metrics": style_metrics,
        "archetype": _determine_archetype(style_metrics, sf_eval),
        "stockfish_eval": sf_eval,
        "recommendations": _build_recommendations(style_metrics, repertoire, sf_eval),
        "opening_book": merged_book,
        "puzzle_candidates": merged_cands,
    }


_PIECE_HINT_EL = {
    chess.PAWN: "πιόνι",
    chess.KNIGHT: "ίππος",
    chess.BISHOP: "αξιωματικός",
    chess.ROOK: "πύργος",
    chess.QUEEN: "βασίλισσα",
    chess.KING: "βασιλιάς",
}
_PIECE_HINT_EN = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}


def extract_puzzles_from_candidates(
    candidates: list[dict[str, Any]],
    engine: chess.engine.SimpleEngine | None = None,
    lock: Any = None,
    max_puzzles: int = 12,
    min_drop_cp: int = 135,
    time_limit: float = 0.045,
) -> list[dict[str, Any]]:
    """Scan saved player-move candidates with Stockfish to extract real tactical puzzles."""
    if not candidates or engine is None:
        return []

    found: list[dict[str, Any]] = []
    seen_fens: set[str] = set()
    # Scan up to 90 candidates so generation completes in ~3-5 seconds
    for cand in candidates[:90]:
        fen = str(cand.get("fen") or "")
        played_uci = str(cand.get("played_uci") or "")
        if not fen or not played_uci or fen in seen_fens:
            continue
        try:
            board = chess.Board(fen)
            played_mv = chess.Move.from_uci(played_uci)
            if played_mv not in board.legal_moves:
                continue
            after = board.copy()
            after.push(played_mv)

            def _scan() -> tuple[int, int | None, int, int | None, list[str]]:
                info_b = engine.analyse(board, chess.engine.Limit(time=time_limit))
                info_a = engine.analyse(after, chess.engine.Limit(time=time_limit))
                sb = info_b["score"].pov(board.turn)
                sa = info_a["score"].pov(after.turn)
                mb = sb.mate()
                ma = sa.mate()
                cp_b = sb.score(mate_score=5000) or 0
                cp_a = -(sa.score(mate_score=5000) or 0)
                pv = [m.uci() for m in (info_b.get("pv") or [])[:4]]
                return int(cp_b), (int(mb) if mb is not None else None), int(cp_a), (int(ma) if ma is not None else None), pv

            if lock is not None:
                with lock:
                    cp_b, mate_b, cp_a, mate_a, pv_uci = _scan()
            else:
                cp_b, mate_b, cp_a, mate_a, pv_uci = _scan()
        except Exception:
            continue

        if not pv_uci:
            continue
        best_uci = pv_uci[0]
        if best_uci == played_uci:
            continue
        drop_cp = max(0, cp_b - cp_a)
        missed_mate = mate_b is not None and mate_b > 0 and (mate_a is None or mate_a >= 0)
        if not missed_mate and drop_cp < min_drop_cp:
            continue
        # Skip already hopelessly lost or trivially crushing positions
        if not missed_mate and (cp_b < -450 or cp_a > 450):
            continue

        try:
            best_mv = chess.Move.from_uci(best_uci)
            if best_mv not in board.legal_moves:
                continue
            best_san = board.san(best_mv)
            piece = board.piece_at(best_mv.from_square)
            piece_el = _PIECE_HINT_EL.get(piece.piece_type if piece else chess.PAWN, "κομμάτι")
            piece_en = _PIECE_HINT_EN.get(piece.piece_type if piece else chess.PAWN, "piece")
            from_sq = chess.square_name(best_mv.from_square)
            pv_san: list[str] = []
            tmp_b = board.copy()
            for u in pv_uci[:4]:
                mv_i = chess.Move.from_uci(u)
                if mv_i in tmp_b.legal_moves:
                    pv_san.append(tmp_b.san(mv_i))
                    tmp_b.push(mv_i)
                else:
                    break
        except Exception:
            continue

        seen_fens.add(fen)
        found.append(
            {
                "fen": fen,
                "color": cand.get("color") or ("white" if board.turn == chess.WHITE else "black"),
                "move_number": int(cand.get("move_number") or board.fullmove_number),
                "solution_uci": best_uci,
                "solution_san": best_san,
                "pv_san": pv_san,
                "played_uci": played_uci,
                "played_san": str(cand.get("played_san") or board.san(played_mv)),
                "eval_before_cp": cp_b,
                "eval_after_cp": cp_a,
                "drop_cp": drop_cp,
                "missed_mate": missed_mate,
                "opening": str(cand.get("opening") or "Standard Chess"),
                "opponent": str(cand.get("opponent") or "Opponent"),
                "game_id": str(cand.get("game_id") or ""),
                "hint_square": from_sq,
                "hint_el": f"Δες πιο προσεκτικά το κομμάτι ({piece_el}) στο {from_sq}.",
                "hint_en": f"Look closely at your {piece_en} on {from_sq}.",
                "severity": "blunder" if (drop_cp >= 220 or missed_mate) else "mistake",
            }
        )
        if len(found) >= max_puzzles * 2:
            break

    # Prioritize missed mates and crisp tactical swings, diversified across games
    found.sort(key=lambda p: (1 if p["missed_mate"] else 0, min(p["drop_cp"], 1200)), reverse=True)
    selected: list[dict[str, Any]] = []
    game_counts: Counter[str] = Counter()
    for pz in found:
        gk = pz["game_id"] or pz["opening"]
        if game_counts[gk] >= 2 and len(found) > max_puzzles:
            continue
        selected.append(pz)
        game_counts[gk] += 1
        if len(selected) >= max_puzzles:
            break
    if len(selected) < max_puzzles:
        for pz in found:
            if pz not in selected:
                selected.append(pz)
            if len(selected) >= max_puzzles:
                break

    for i, pz in enumerate(selected, start=1):
        pz["id"] = f"pz_{i}"
    return selected


def extract_puzzles_from_pgns(
    pgn_texts: list[str],
    username: str = "",
    engine: chess.engine.SimpleEngine | None = None,
    lock: Any = None,
    max_puzzles: int = 12,
    min_drop_cp: int = 130,
) -> list[dict[str, Any]]:
    """Collect candidates from raw PGN strings and extract Stockfish tactical puzzles."""
    temp_profile = build_profile_from_pgns(
        pgn_texts,
        username=username,
        learn_both_if_unmatched=not bool(username),
        sample_positions_limit=0,
    )
    return extract_puzzles_from_candidates(
        temp_profile.get("puzzle_candidates") or [],
        engine=engine,
        lock=lock,
        max_puzzles=max_puzzles,
        min_drop_cp=min_drop_cp,
    )


def extract_lichess_game_id(raw: str) -> str | None:
    """Extract an 8-char Lichess game ID from a plain ID or full URL."""
    s = raw.strip()
    if not s:
        return None
    m = re.search(r"lichess\.org/([a-zA-Z0-9]{8})", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9]{8,12}", s):
        return s[:8]
    return None


def fetch_specific_game_pgns(
    game_ids: list[str],
    access_token: str | None = None,
    timeout: int = 20,
) -> list[str]:
    """Download PGNs for specific Lichess game IDs."""
    headers = {"Accept": "application/x-chess-pgn", "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    pgns: list[str] = []
    for raw_id in game_ids[:30]:
        gid = extract_lichess_game_id(raw_id)
        if not gid:
            continue
        resp = requests.get(
            f"{LICHESS_API}/game/export/{gid}",
            params={"clocks": "false", "evals": "false", "opening": "true"},
            headers=headers,
            timeout=timeout,
        )
        if resp.status_code == 200 and resp.text.strip():
            pgns.append(resp.text)
    return pgns


ALLOWED_PERF_TYPES = {"ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence"}


def fetch_and_build_profile(
    username: str,
    max_games: int = 80,
    access_token: str | None = None,
    perf_types: list[str] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Download a user's recent Lichess games (filtered by time controls) and build their weighted style profile."""
    username = username.strip()
    if not username:
        raise ValueError("Missing Lichess username.")

    clean_perfs = [p for p in (perf_types or []) if p in ALLOWED_PERF_TYPES]
    if not clean_perfs:
        clean_perfs = ["ultraBullet", "bullet", "blitz", "rapid", "classical"]

    headers = {
        "Accept": "application/x-ndjson",
        "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)",
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    resp = requests.get(
        f"{LICHESS_API}/api/games/user/{username}",
        params={
            "max": min(200, max(10, int(max_games))),
            "pgnInJson": "true",
            "opening": "true",
            "perfType": ",".join(clean_perfs),
        },
        headers=headers,
        timeout=timeout,
    )
    resp.raise_for_status()

    pgns: list[str] = []
    for line in resp.text.splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        pgn = item.get("pgn")
        if pgn:
            pgns.append(pgn)

    profile = build_profile_from_pgns(pgns, username)
    profile["perf_types"] = clean_perfs
    if profile["games_analyzed"] > 0:
        save_user_profile({k: v for k, v in profile.items() if not k.startswith("_")})
    return profile


def summarize_profile(profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return UI-friendly profile report without the full opening book payload."""
    if not profile:
        return None
    return {
        "username": profile.get("username"),
        "games_analyzed": profile.get("games_analyzed", 0),
        "positions_indexed": profile.get("positions_indexed", 0),
        "total_player_moves": profile.get("total_player_moves", 0),
        "updated_at": profile.get("updated_at"),
        "perf_types": profile.get("perf_types", []),
        "weighting": profile.get("weighting", "recency_decay + outcome_boost"),
        "top_openings": profile.get("top_openings", []),
        "repertoire": profile.get("repertoire", {"white": [], "black": []}),
        "style_metrics": profile.get("style_metrics", {}),
        "archetype": profile.get("archetype"),
        "stockfish_eval": profile.get("stockfish_eval"),
        "recommendations": profile.get("recommendations", []),
    }
