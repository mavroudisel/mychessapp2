"""Background Lichess Bot Worker powered by ONNX Runtime + Stockfish Blunder Safety Guard.

IMPORTANT: This file MUST NEVER import `torch`. Production runs on Render Free (512MB RAM)
using only `onnxruntime`, `numpy`, `python-chess`, and `requests`.

Features:
- Connects to Lichess Bot Event Stream (`GET /api/stream/event`).
- Auto-accepts **casual standard** challenges; politely declines rated or variant games.
- Selects the top legal move predicted by `my_chess_bot.onnx` + `vocab.npz`.
- Applies a **Blunder Safety Guard**: replaces the ONNX move with Stockfish's best move
  only if the evaluation drop exceeds `BLUNDER_THRESHOLD_CP` (default: 250 cp), preserving
  the cloned player's style while avoiding hanging pieces.
- Gracefully works in heuristic fallback mode if ONNX model or Stockfish is missing.
"""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import chess
import chess.engine
import numpy as np
import requests
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bot_worker")

LICHESS_API = "https://lichess.org"
PIECE_CHANNELS: dict[str, int] = {
    "P": 0,
    "N": 1,
    "B": 2,
    "R": 3,
    "Q": 4,
    "K": 5,
    "p": 6,
    "n": 7,
    "b": 8,
    "r": 9,
    "q": 10,
    "k": 11,
}
PIECE_VALUES_CP: dict[chess.PieceType, int] = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 20000,
}


def board_to_tensor(board: chess.Board) -> np.ndarray:
    """Encode a chess.Board as a (1, 12, 8, 8) float32 tensor for ONNX inference."""
    tensor = np.zeros((1, 12, 8, 8), dtype=np.float32)
    for square, piece in board.piece_map().items():
        ch = PIECE_CHANNELS[piece.symbol()]
        row = 7 - chess.square_rank(square)
        col = chess.square_file(square)
        tensor[0, ch, row, col] = 1.0
    return tensor


# Curated varied human opening book (prevents repetitive robotic Stockfish openings!)
HUMAN_OPENING_BOOK: dict[str, list[tuple[str, int]]] = {
    # Starting position — White variety (Italian, QG, London, English, Reti)
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w": [("e2e4", 42), ("d2d4", 35), ("c2c4", 13), ("g1f3", 10)],
    # vs 1. e4 — Black variety (Sicilian, e5, French, Caro-Kann, Scandinavian)
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b": [("c7c5", 32), ("e7e5", 30), ("e7e6", 15), ("c7c6", 15), ("d7d5", 8)],
    # vs 1. d4 — Black variety (Nf6, d5, e6, f5)
    "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b": [("g8f6", 40), ("d7d5", 36), ("e7e6", 14), ("c7c5", 10)],
    # 1. e4 e5 -> Nf3, Nc3, Bc4, f4
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w": [("g1f3", 68), ("f1c4", 16), ("b1c3", 10), ("f2f4", 6)],
    # 1. e4 e5 2. Nf3 -> Nc6, Nf6, d6
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b": [("b8c6", 70), ("g8f6", 20), ("d7d6", 10)],
    # 1. e4 e5 2. Nf3 Nc6 -> Bc4 (Italian), Bb5 (Ruy), d4 (Scotch), Nc3
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w": [("f1c4", 42), ("f1b5", 38), ("d2d4", 14), ("b1c3", 6)],
    # Italian: 3. Bc4 -> Bc5, Nf6
    "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b": [("f8c5", 58), ("g8f6", 42)],
    # Sicilian: 1. e4 c5 -> Nf3, Nc3, c3 (Alapin)
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w": [("g1f3", 65), ("b1c3", 20), ("c2c3", 15)],
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R b": [("d7d6", 42), ("b8c6", 34), ("e7e6", 24)],
    # French: 1. e4 e6 -> d4, Nf3
    "rnbqkbnr/pppp1ppp/4p3/8/4P3/8/PPPP1PPP/RNBQKBNR w": [("d2d4", 82), ("g1f3", 10), ("d2d3", 8)],
    "rnbqkbnr/pppp1ppp/4p3/8/3PP3/8/PPP2PPP/RNBQKBNR b": [("d7d5", 90), ("c7c5", 10)],
    # Caro-Kann: 1. e4 c6 -> d4
    "rnbqkbnr/pp1ppppp/2p5/8/4P3/8/PPPP1PPP/RNBQKBNR w": [("d2d4", 85), ("b1c3", 15)],
    "rnbqkbnr/pp1ppppp/2p5/8/3PP3/8/PPP2PPP/RNBQKBNR b": [("d7d5", 95), ("g7g6", 5)],
    # Queen's Gambit / London: 1. d4 d5 -> c4, Bf4, Nf3
    "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w": [("c2c4", 55), ("c1f4", 28), ("g1f3", 17)],
    # 1. d4 Nf6 -> c4, Bf4, Nf3
    "rnbqkb1r/pppppppp/5n2/8/3P4/8/PPP1PPPP/RNBQKBNR w": [("c2c4", 58), ("c1f4", 22), ("g1f3", 20)],
    # 1. d4 Nf6 2. c4 -> e6, g6, c5
    "rnbqkb1r/pppppppp/5n2/8/2PP4/8/PP2PPPP/RNBQKBNR b": [("e7e6", 45), ("g7g6", 40), ("c7c5", 15)],
    # 1. c4 (English) -> e5, Nf6, c5
    "rnbqkbnr/pppppppp/8/8/2P5/8/PP1PPPPP/RNBQKBNR b": [("e7e5", 35), ("g8f6", 35), ("c7c5", 30)],
    # 1. Nf3 (Reti) -> d5, Nf6, c5
    "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b": [("d7d5", 45), ("g8f6", 40), ("c7c5", 15)],
}


def _weighted_choice(candidates: list[tuple[chess.Move, float]]) -> tuple[chess.Move, float]:
    total = sum(max(0.0, w) for _, w in candidates)
    if total <= 0:
        mv = random.choice([m for m, _ in candidates])
        return mv, 1.0 / len(candidates)
    r = random.random() * total
    acc = 0.0
    for mv, w in candidates:
        acc += max(0.0, w)
        if r <= acc:
            return mv, max(0.0, w) / total
    mv, w = candidates[-1]
    return mv, max(0.0, w) / total


def find_stockfish_binary(explicit_path: str | None = None) -> str | None:
    """Locate a Stockfish executable from explicit env var, ./bin/, or PATH."""
    candidates = [
        explicit_path,
        os.getenv("STOCKFISH_PATH"),
        str(Path(__file__).resolve().parent / "bin" / "stockfish"),
        "/usr/games/stockfish",
        "/usr/local/bin/stockfish",
        "/usr/bin/stockfish",
        shutil.which("stockfish"),
    ]
    for path in candidates:
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


def _heuristic_eval_cp(board: chess.Board) -> int:
    """Fast fallback evaluation from the side-to-move's perspective (used only without Stockfish)."""
    if board.is_checkmate():
        return -100_000
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    score = 0
    for piece_type, val in PIECE_VALUES_CP.items():
        if piece_type == chess.KING:
            continue
        score += len(board.pieces(piece_type, chess.WHITE)) * val
        score -= len(board.pieces(piece_type, chess.BLACK)) * val
    return score if board.turn == chess.WHITE else -score


class PersonalizedBotEngine:
    """ONNX policy model + Stockfish blunder safety guard (zero PyTorch dependency)."""

    def __init__(
        self,
        model_path: str | Path = "my_chess_bot.onnx",
        vocab_path: str | Path = "vocab.npz",
        stockfish_path: str | None = None,
        blunder_threshold_cp: int = 250,
        sf_time_limit: float = 0.25,
    ) -> None:
        self.model_path = Path(model_path)
        self.vocab_path = Path(vocab_path)
        self.blunder_threshold_cp = int(blunder_threshold_cp)
        self.sf_time_limit = float(sf_time_limit)
        self._sf_lock = threading.Lock()
        self._session: Any = None
        self._input_name: str = "board"
        self._idx_to_uci: list[str] = []
        self._uci_to_idx: dict[str, int] = {}
        self._engine: chess.engine.SimpleEngine | None = None
        self.target_username: str = os.getenv("TARGET_USERNAME", "human-clone")
        self._user_profile: dict[str, Any] | None = None
        self._profile_lock = threading.Lock()

        self._load_onnx()
        self.stockfish_path = find_stockfish_binary(stockfish_path)
        self._init_stockfish()

    def set_user_profile(self, profile: dict[str, Any] | None) -> None:
        """Activate a personalized style profile built from the logged-in player's Lichess games."""
        with self._profile_lock:
            self._user_profile = profile
            if profile and profile.get("username"):
                self.target_username = str(profile["username"])
                logger.info(
                    "Activated personalized style profile for @%s (%d games, %d positions)",
                    self.target_username,
                    profile.get("games_analyzed", 0),
                    profile.get("positions_indexed", 0),
                )

    @property
    def active_profile(self) -> dict[str, Any] | None:
        with self._profile_lock:
            return self._user_profile

    def predict_profile_move(
        self,
        board: chess.Board,
        user_profile: dict[str, Any] | None = None,
    ) -> tuple[chess.Move | None, float]:
        """Return (most_frequent_legal_move, frequency_share) from the given or active user profile."""
        if user_profile is not None:
            profile = user_profile
        else:
            with self._profile_lock:
                profile = self._user_profile
        if not profile:
            return None, 0.0
        book = profile.get("opening_book") or {}
        parts = board.fen().split(" ")
        key = f"{parts[0]} {parts[1]}"
        counts = book.get(key)
        if not counts:
            return None, 0.0

        legal_map = {mv.uci(): mv for mv in board.legal_moves}
        candidates = [(legal_map[u], float(w)) for u, w in counts.items() if u in legal_map]
        if not candidates:
            return None, 0.0
        # Weighted sampling among the user's top moves so the bot shows authentic variety!
        candidates.sort(key=lambda item: item[1], reverse=True)
        return _weighted_choice(candidates[:4])

    def predict_opening_book_move(self, board: chess.Board) -> tuple[chess.Move | None, float]:
        """Return a varied opening move: prefers indexed local PGN Opening DB, else built-in human book."""
        if board.fullmove_number > 28:
            return None, 0.0

        # 1. Local compiled PGN Opening Database (if built with opening_db.py)
        try:
            from opening_db import lookup_opening_position

            db_hit = lookup_opening_position(board, limit=6)
            if db_hit and db_hit.get("moves"):
                legal_map = {mv.uci(): mv for mv in board.legal_moves}
                cands = [
                    (legal_map[m["uci"]], float(m["games"]))
                    for m in db_hit["moves"]
                    if m["uci"] in legal_map
                ]
                if cands:
                    return _weighted_choice(cands[:4])
        except Exception:
            pass

        # 2. Built-in curated human opening book
        if board.fullmove_number > 8:
            return None, 0.0
        parts = board.fen().split(" ")
        key = f"{parts[0]} {parts[1]}"
        entries = HUMAN_OPENING_BOOK.get(key)
        if not entries:
            return None, 0.0
        legal_map = {mv.uci(): mv for mv in board.legal_moves}
        candidates = [(legal_map[u], float(w)) for u, w in entries if u in legal_map]
        if not candidates:
            return None, 0.0
        return _weighted_choice(candidates)

    @property
    def has_onnx(self) -> bool:
        return self._session is not None and bool(self._idx_to_uci)

    @property
    def has_stockfish(self) -> bool:
        return self._engine is not None

    def _load_onnx(self) -> None:
        if not self.model_path.exists() or not self.vocab_path.exists():
            logger.warning(
                "ONNX model (%s) or vocab (%s) not found; running in engine/heuristic fallback mode.",
                self.model_path,
                self.vocab_path,
            )
            return
        try:
            import onnxruntime as ort

            sess_opts = ort.SessionOptions()
            sess_opts.intra_op_num_threads = 1
            sess_opts.inter_op_num_threads = 1
            self._session = ort.InferenceSession(
                str(self.model_path),
                sess_options=sess_opts,
                providers=["CPUExecutionProvider"],
            )
            self._input_name = self._session.get_inputs()[0].name
            vocab = np.load(self.vocab_path, allow_pickle=False)
            self._idx_to_uci = [str(m) for m in vocab["idx_to_uci"].tolist()]
            self._uci_to_idx = {u: i for i, u in enumerate(self._idx_to_uci)}
            if "metadata" in vocab:
                meta = json.loads(str(vocab["metadata"].item()))
                self.target_username = meta.get("target_username", self.target_username)
            logger.info(
                "Loaded ONNX model %s (%d moves, cloned style: %s)",
                self.model_path,
                len(self._idx_to_uci),
                self.target_username,
            )
        except Exception as exc:
            logger.error("Failed to load ONNX model: %s", exc)
            self._session = None

    def _init_stockfish(self) -> None:
        if not self.stockfish_path:
            logger.warning("Stockfish binary not found; blunder safety guard will use heuristic fallback.")
            return
        try:
            self._engine = chess.engine.SimpleEngine.popen_uci(self.stockfish_path)
            self._engine.configure({"Threads": 1, "Hash": 32})
            logger.info("Stockfish safety guard initialized from %s", self.stockfish_path)
        except Exception as exc:
            logger.error("Failed to start Stockfish (%s): %s", self.stockfish_path, exc)
            self._engine = None

    def close(self) -> None:
        with self._sf_lock:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:
                    pass
                self._engine = None

    def predict_onnx_move(self, board: chess.Board) -> tuple[chess.Move | None, float]:
        """Return (top_legal_move, confidence) predicted by ONNX, or (None, 0.0)."""
        if not self.has_onnx:
            return None, 0.0

        legal_moves = list(board.legal_moves)
        if not legal_moves:
            return None, 0.0

        x = board_to_tensor(board)
        logits = self._session.run(None, {self._input_name: x})[0][0]

        scored: list[tuple[chess.Move, float]] = []
        for move in legal_moves:
            idx = self._uci_to_idx.get(move.uci())
            if idx is not None and idx < len(logits):
                scored.append((move, float(logits[idx])))

        if not scored:
            return None, 0.0

        max_logit = max(s for _, s in scored)
        exp_vals = [float(np.exp(s - max_logit)) for _, s in scored]
        total = sum(exp_vals) or 1.0
        best_idx = max(range(len(scored)), key=lambda i: exp_vals[i])
        return scored[best_idx][0], exp_vals[best_idx] / total

    def _eval_position_cp(self, board: chess.Board) -> tuple[int, chess.Move | None]:
        """Return (eval_cp from side-to-move perspective, best_move)."""
        if self._engine is not None:
            with self._sf_lock:
                info = self._engine.analyse(board, chess.engine.Limit(time=self.sf_time_limit))
                score = info["score"].pov(board.turn)
                cp = score.score(mate_score=100_000)
                pv = info.get("pv") or []
                return int(cp if cp is not None else 0), (pv[0] if pv else None)

        # Lightweight 1-ply + capture-aware heuristic fallback
        legal = list(board.legal_moves)
        if not legal:
            return _heuristic_eval_cp(board), None
        best_move = legal[0]
        best_score = -10**9
        for mv in legal:
            b = board.copy()
            b.push(mv)
            val = -_heuristic_eval_cp(b)
            # Slight center preference so opening moves look natural
            if chess.square_name(mv.to_square) in ("e4", "d4", "e5", "d5", "c4", "f3", "c3", "f6", "c6"):
                val += 15
            if val > best_score:
                best_score = val
                best_move = mv
        return int(best_score), best_move

    def _pick_style_biased_sf_move(
        self,
        board: chess.Board,
        best_eval_cp: int,
        best_sf_move: chess.Move | None,
        user_profile: dict[str, Any] | None = None,
    ) -> tuple[chess.Move | None, str]:
        """When out of the user's opening book, select among strong Stockfish MultiPV=4
        candidates biased toward the user's measured style (aggression, captures, castling).
        Avoids erratic blunders while still feeling like the player's style!
        """
        if user_profile is not None:
            profile = user_profile
        else:
            with self._profile_lock:
                profile = self._user_profile
        if not profile or self._engine is None:
            return best_sf_move, ("stockfish" if self.has_stockfish else "heuristic")

        metrics = profile.get("style_metrics") or {}
        aggression = float(metrics.get("aggression_score", 35.0)) / 100.0
        castling_pref = float(metrics.get("castling_rate", 0.5))

        with self._sf_lock:
            try:
                infos = self._engine.analyse(
                    board,
                    chess.engine.Limit(time=self.sf_time_limit),
                    multipv=4,
                )
            except Exception:
                return best_sf_move, "stockfish"

        best_score = -10**9
        chosen = best_sf_move
        for info in infos:
            pv = info.get("pv") or []
            if not pv:
                continue
            mv = pv[0]
            cp = info["score"].pov(board.turn).score(mate_score=100_000)
            if cp is None:
                continue
            # Never pick a move worse than 90 cp below the top move
            if best_eval_cp - int(cp) > 90:
                continue
            style_bonus = 0.0
            if board.gives_check(mv):
                style_bonus += 26.0 * aggression
            if board.is_capture(mv):
                style_bonus += 18.0 * aggression
            if board.is_castling(mv):
                style_bonus += 32.0 * castling_pref
            combined = float(cp) + style_bonus
            if combined > best_score:
                best_score = combined
                chosen = mv
        return chosen, "user_style_stockfish"

    def choose_move(
        self,
        board: chess.Board,
        user_profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Choose the bot's move: user style profile -> ONNX -> style-biased Stockfish."""
        legal_moves = list(board.legal_moves)
        if not legal_moves:
            raise ValueError("No legal moves available.")

        clone_name = (
            str(user_profile.get("username"))
            if (user_profile and user_profile.get("username"))
            else self.target_username
        )
        profile_move, profile_conf = self.predict_profile_move(board, user_profile=user_profile)
        onnx_move, onnx_conf = self.predict_onnx_move(board) if profile_move is None else (None, 0.0)
        book_move, book_conf = (
            self.predict_opening_book_move(board)
            if (profile_move is None and onnx_move is None)
            else (None, 0.0)
        )
        best_eval_cp, best_sf_move = self._eval_position_cp(board)

        if profile_move is not None:
            candidate_move = profile_move
            candidate_source = "user_profile"
            candidate_conf = profile_conf
        elif onnx_move is not None:
            candidate_move = onnx_move
            candidate_source = "onnx"
            candidate_conf = onnx_conf
        elif book_move is not None:
            candidate_move = book_move
            candidate_source = "human_opening_book"
            candidate_conf = book_conf
        else:
            styled_move, styled_source = self._pick_style_biased_sf_move(
                board, best_eval_cp, best_sf_move, user_profile=user_profile
            )
            chosen = styled_move or legal_moves[0]
            return {
                "move": chosen,
                "uci": chosen.uci(),
                "san": board.san(chosen),
                "source": styled_source,
                "guard_triggered": False,
                "onnx_confidence": 0.0,
                "eval_loss_cp": 0,
                "clone_target": clone_name,
            }

        after_cand = board.copy()
        after_cand.push(candidate_move)
        opp_eval_cp, _ = self._eval_position_cp(after_cand)
        cand_eval_cp = -opp_eval_cp
        eval_loss_cp = max(0, best_eval_cp - cand_eval_cp)

        if eval_loss_cp > self.blunder_threshold_cp and best_sf_move is not None:
            return {
                "move": best_sf_move,
                "uci": best_sf_move.uci(),
                "san": board.san(best_sf_move),
                "source": "stockfish_guard" if self.has_stockfish else "heuristic_guard",
                "guard_triggered": True,
                "rejected_onnx_uci": candidate_move.uci(),
                "rejected_onnx_san": board.san(candidate_move),
                "rejected_source": candidate_source,
                "onnx_confidence": round(candidate_conf, 3),
                "eval_loss_cp": int(eval_loss_cp),
                "clone_target": clone_name,
            }

        return {
            "move": candidate_move,
            "uci": candidate_move.uci(),
            "san": board.san(candidate_move),
            "source": candidate_source,
            "guard_triggered": False,
            "onnx_confidence": round(candidate_conf, 3),
            "eval_loss_cp": int(eval_loss_cp),
            "clone_target": clone_name,
        }


class LichessBotWorker:
    """Streams Lichess bot events and plays casual games with PersonalizedBotEngine."""

    def __init__(
        self,
        token: str,
        engine: PersonalizedBotEngine,
        bot_username: str = "vas_ai_bot1",
    ) -> None:
        self.token = token
        self.engine = engine
        self.bot_username = bot_username
        self.headers = {
            "Authorization": f"Bearer {token}",
            "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)",
        }
        self._stop_event = threading.Event()
        self._active_games: set[str] = set()
        self._games_lock = threading.Lock()

    def stop(self) -> None:
        self._stop_event.set()

    def _accept_challenge(self, challenge_id: str) -> None:
        resp = requests.post(f"{LICHESS_API}/api/challenge/{challenge_id}/accept", headers=self.headers, timeout=15)
        if resp.status_code == 200:
            logger.info("Accepted casual challenge %s", challenge_id)
        else:
            logger.warning("Failed to accept %s: %s %s", challenge_id, resp.status_code, resp.text)

    def _decline_challenge(self, challenge_id: str, reason: str = "casual") -> None:
        requests.post(
            f"{LICHESS_API}/api/challenge/{challenge_id}/decline",
            headers=self.headers,
            data={"reason": reason},
            timeout=15,
        )
        logger.info("Declined challenge %s (reason=%s)", challenge_id, reason)

    def _send_move(self, game_id: str, uci: str) -> None:
        resp = requests.post(
            f"{LICHESS_API}/api/bot/game/{game_id}/move/{uci}",
            headers=self.headers,
            timeout=15,
        )
        if resp.status_code != 200:
            logger.warning("Failed to send move %s in game %s: %s %s", uci, game_id, resp.status_code, resp.text)

    def _play_game(self, game_id: str) -> None:
        with self._games_lock:
            if game_id in self._active_games:
                return
            self._active_games.add(game_id)

        logger.info("Starting game stream for %s", game_id)
        my_color: chess.Color | None = None
        initial_fen: str | None = None

        try:
            with requests.get(
                f"{LICHESS_API}/api/bot/game/stream/{game_id}",
                headers=self.headers,
                stream=True,
                timeout=90,
            ) as stream:
                stream.raise_for_status()
                for line in stream.iter_lines(decode_unicode=True):
                    if self._stop_event.is_set():
                        break
                    if not line:
                        continue
                    event = json.loads(line)
                    etype = event.get("type")

                    if etype == "gameFull":
                        white_id = (event.get("white", {}).get("id") or "").lower()
                        my_color = chess.WHITE if white_id == self.bot_username.lower() else chess.BLACK
                        initial_fen = event.get("initialFen")
                        state = event.get("state", {})
                    elif etype == "gameState":
                        state = event
                    else:
                        continue

                    if state.get("status") != "started":
                        logger.info("Game %s ended with status=%s", game_id, state.get("status"))
                        break

                    moves_str = (state.get("moves") or "").strip()
                    board = (
                        chess.Board()
                        if not initial_fen or initial_fen == "startpos"
                        else chess.Board(initial_fen)
                    )
                    if moves_str:
                        for uci in moves_str.split():
                            board.push_uci(uci)

                    if my_color is not None and board.turn == my_color and not board.is_game_over():
                        choice = self.engine.choose_move(board)
                        logger.info(
                            "[%s] Playing %s (source=%s, guard=%s, loss_cp=%d)",
                            game_id,
                            choice["san"],
                            choice["source"],
                            choice["guard_triggered"],
                            choice["eval_loss_cp"],
                        )
                        self._send_move(game_id, choice["uci"])
        except Exception as exc:
            logger.error("Error in game %s: %s", game_id, exc)
        finally:
            with self._games_lock:
                self._active_games.discard(game_id)

    def run_forever(self) -> None:
        """Listen to Lichess event stream with automatic reconnection."""
        logger.info("Bot worker started for @%s", self.bot_username)
        while not self._stop_event.is_set():
            try:
                with requests.get(
                    f"{LICHESS_API}/api/stream/event",
                    headers=self.headers,
                    stream=True,
                    timeout=90,
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines(decode_unicode=True):
                        if self._stop_event.is_set():
                            break
                        if not line:
                            continue
                        event = json.loads(line)
                        etype = event.get("type")

                        if etype == "challenge":
                            challenge = event.get("challenge", {})
                            cid = challenge.get("id")
                            rated = bool(challenge.get("rated", False))
                            variant_key = (challenge.get("variant", {}).get("key") or "standard").lower()
                            if variant_key != "standard":
                                self._decline_challenge(cid, reason="standard")
                            elif rated:
                                self._decline_challenge(cid, reason="casual")
                            else:
                                self._accept_challenge(cid)
                        elif etype == "gameStart":
                            gid = event.get("game", {}).get("gameId") or event.get("game", {}).get("id")
                            if gid:
                                threading.Thread(target=self._play_game, args=(gid,), daemon=True).start()
            except requests.RequestException as exc:
                if self._stop_event.is_set():
                    break
                logger.warning("Event stream disconnected (%s); retrying in 5s...", exc)
                time.sleep(5)


def main() -> None:
    token = os.getenv("LICHESS_BOT_TOKEN", "").strip()
    bot_username = os.getenv("BOT_USERNAME", "vas_ai_bot1").strip()
    model_path = os.getenv("ONNX_MODEL_PATH", "my_chess_bot.onnx")
    vocab_path = os.getenv("VOCAB_PATH", "vocab.npz")
    threshold_cp = int(os.getenv("BLUNDER_THRESHOLD_CP", "250"))

    if not token:
        logger.error("LICHESS_BOT_TOKEN is not set. Export it in .env or environment before running bot_worker.py.")
        sys.exit(1)

    engine = PersonalizedBotEngine(
        model_path=model_path,
        vocab_path=vocab_path,
        blunder_threshold_cp=threshold_cp,
    )
    worker = LichessBotWorker(token=token, engine=engine, bot_username=bot_username)

    def _shutdown(_sig: int, _frame: Any) -> None:
        logger.info("Shutting down bot worker...")
        worker.stop()
        engine.close()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        worker.run_forever()
    finally:
        engine.close()


if __name__ == "__main__":
    main()
