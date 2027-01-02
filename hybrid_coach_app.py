"""Cloud AI Chess Coach & Personalized Bot — Flask Web App (Take Take Take style).

Features:
- Lichess OAuth2 PKCE login (scopes: board:play challenge:write)
- Human Pairing via Lichess Board API:
    * Random Seek (Rapid / Classical)
    * Direct Challenge by username (Bullet / Blitz / Rapid / Classical)
    * Live SSE game stream proxy + move/resign/draw endpoints
- Play vs AI Coach Bot (casual pairing with BOT_USERNAME, OR instant local browser bot)
- Post-Game Recap Feed (Lichess recent games or curated Greek demo games)
- 3-Tier AI Coach Engine (Stockfish -> python-chess Tactical Facts -> Gemini Flash / Greek fallback)
- Fair Play by Design: server-side AND client-side suppression of eval/best-move/arrows/AI
  commentary during live human or rated games.
"""

from __future__ import annotations

import atexit
import io
import json
import logging
import math
import os
import secrets
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

import chess
import chess.engine
import chess.pgn
import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, session, stream_with_context, url_for

from bot_worker import PIECE_VALUES_CP, PersonalizedBotEngine, find_stockfish_binary
from coach_llm import DEFAULT_GEMINI_MODEL, generate_chat_reply, generate_coach_comment
from lichess_auth import (
    DEFAULT_SCOPES,
    build_authorization_url,
    exchange_code_for_token,
    fetch_account_profile,
    generate_pkce_pair,
    generate_state,
    revoke_token,
)
from opening_db import get_opening_db_stats, lookup_opening_position
from player_style import (
    build_profile_from_pgns,
    evaluate_profile_with_stockfish,
    extract_puzzles_from_candidates,
    extract_puzzles_from_pgns,
    fetch_and_build_profile,
    fetch_specific_game_pgns,
    load_user_profile,
    merge_profiles,
    save_user_profile,
    summarize_profile,
)
from tactical_detector import detect_game_phase, extract_tactical_facts, find_hanging_pieces, line_uci_to_san
from usage_stats import get_llm_quota_status, get_stats_summary, log_event, log_llm_usage

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("hybrid_coach_app")

LICHESS_API = "https://lichess.org"
BOT_USERNAME = os.getenv("BOT_USERNAME", "vas_ai_bot1").strip()
TARGET_USERNAME = os.getenv("TARGET_USERNAME", "my_player").strip()
LICHESS_CLIENT_ID = os.getenv("LICHESS_CLIENT_ID", "cloud-ai-chess-coach").strip()
STOCKFISH_TIME_LIMIT = float(os.getenv("STOCKFISH_TIME_LIMIT", "0.18"))
STOCKFISH_DEPTH = int(os.getenv("STOCKFISH_DEPTH", "12"))
BLUNDER_THRESHOLD_CP = int(os.getenv("BLUNDER_THRESHOLD_CP", "250"))

# Curated Greek demo games for immediate Recap Feed & Post-Game Review experience
DEMO_GAMES: list[dict[str, Any]] = [
    {
        "id": "demo-italian-01",
        "title": "Ιταλική Παρτίδα — Επίθεση στο f7",
        "white": "vas_player",
        "black": BOT_USERNAME,
        "whiteRating": 1540,
        "blackRating": 1620,
        "speed": "rapid",
        "perf": "Rapid 10+0",
        "rated": False,
        "status": "mate",
        "winner": "white",
        "opening": "Italian Game: Two Knights Defense",
        "date": "Σήμερα",
        "source": "demo",
        "pgn": (
            '[Event "Casual Rapid"]\n'
            f'[White "vas_player"]\n[Black "{BOT_USERNAME}"]\n'
            '[Result "1-0"]\n[Opening "Italian Game: Fried Liver Attack"]\n\n'
            "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 6. Nxf7 Kxf7 "
            "7. Qf3+ Ke6 8. Nc3 Nb4 9. Qe4 c6 10. a3 Na6 11. d4 Nc7 12. Qxe5+ Kf7 "
            "13. O-O Be6 14. Re1 Bd6 15. Qh5+ g6 16. Qf3+ Qf6 17. Rxe6 Kxe6 18. Bxd5+ 1-0"
        ),
    },
    {
        "id": "demo-sicilian-02",
        "title": "Σικελική Άμυνα — Τακτική Γκάφα στο Κέντρο",
        "white": "nikos_chess",
        "black": "vas_player",
        "whiteRating": 1610,
        "blackRating": 1548,
        "speed": "blitz",
        "perf": "Blitz 5+3",
        "rated": True,
        "status": "resign",
        "winner": "black",
        "opening": "Sicilian Defense: Open",
        "date": "Χθες",
        "source": "demo",
        "pgn": (
            '[Event "Rated Blitz"]\n'
            '[White "nikos_chess"]\n[Black "vas_player"]\n'
            '[Result "0-1"]\n[Opening "Sicilian Defense: Open"]\n\n'
            "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Bg5 e6 "
            "7. f4 Be7 8. Qf3 Qc7 9. O-O-O Nbd7 10. g4 b5 11. Bxf6 Nxf6 "
            "12. g5 Nd7 13. f5 Bxg5+ 14. Kb1 Ne5 15. Qh5 Qe7 16. Nxe6 Bxe6 "
            "17. fxe6 O-O 18. Nd5 Qd8 19. e7 Bxe7 0-1"
        ),
    },
    {
        "id": "demo-london-03",
        "title": "Σύστημα Λονδίνου — Παγίδα στη Διάγωνο",
        "white": "vas_player",
        "black": "elena_k",
        "whiteRating": 1552,
        "blackRating": 1525,
        "speed": "classical",
        "perf": "Classical 15+10",
        "rated": True,
        "status": "outoftime",
        "winner": "white",
        "opening": "London System",
        "date": "Πριν 2 ημέρες",
        "source": "demo",
        "pgn": (
            '[Event "Rated Classical"]\n'
            '[White "vas_player"]\n[Black "elena_k"]\n'
            '[Result "1-0"]\n[Opening "London System"]\n\n'
            "1. d4 d5 2. Bf4 Nf6 3. e3 c5 4. c3 Nc6 5. Nd2 e6 6. Ngf3 Bd6 "
            "7. Bg3 O-O 8. Bd3 b6 9. e4 Be7 10. e5 Nh5 11. Ng5 g6 12. Nxh7 Kxh7 "
            "13. Qxh5+ Kg7 14. Qg4 1-0"
        ),
    },
]

# Simple piece-square bonus for center control (fallback only when Stockfish is absent)
CENTER_SQUARES = {chess.E4, chess.D4, chess.E5, chess.D5}
EXTENDED_CENTER = {chess.C3, chess.D3, chess.E3, chess.F3, chess.C4, chess.F4, chess.C5, chess.F5, chess.C6, chess.D6, chess.E6, chess.F6}


class CoachAnalysisEngine:
    """Thread-safe Stockfish analyzer with graceful heuristic fallback when Stockfish is missing."""

    def __init__(self, stockfish_path: str | None = None) -> None:
        self.stockfish_path = find_stockfish_binary(stockfish_path)
        self._engine: chess.engine.SimpleEngine | None = None
        self._lock = threading.Lock()
        self._eval_cache: "OrderedDict[tuple[str, bool, int, int | None, bool], dict[str, Any]]" = OrderedDict()
        self._cache_max = 1024
        self._init_engine()

    @property
    def has_stockfish(self) -> bool:
        return self._engine is not None

    def _init_engine(self) -> None:
        if not self.stockfish_path:
            logger.warning("Stockfish not found; running analyzer in lightweight python-chess fallback mode.")
            return
        try:
            self._engine = chess.engine.SimpleEngine.popen_uci(self.stockfish_path)
            self._engine.configure({"Threads": 1, "Hash": 32})
            logger.info("Coach Stockfish engine ready: %s", self.stockfish_path)
        except Exception as exc:
            logger.error("Could not start Stockfish (%s): %s", self.stockfish_path, exc)
            self._engine = None

    def close(self) -> None:
        with self._lock:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:
                    pass
                self._engine = None

    def _fallback_static_cp(self, board: chess.Board) -> tuple[int, int | None]:
        """Return (cp, mate) from side-to-move perspective without Stockfish."""
        if board.is_checkmate():
            return -100_000, -0
        if board.is_stalemate() or board.is_insufficient_material():
            return 0, None
        score = 0
        for sq, piece in board.piece_map().items():
            val = PIECE_VALUES_CP.get(piece.piece_type, 0)
            if piece.piece_type == chess.KING:
                val = 0
            bonus = 0
            if piece.piece_type in (chess.PAWN, chess.KNIGHT, chess.BISHOP):
                if sq in CENTER_SQUARES:
                    bonus = 24
                elif sq in EXTENDED_CENTER:
                    bonus = 10
            if piece.color == chess.WHITE:
                score += val + bonus
            else:
                score -= val + bonus
        # Slight mobility bonus
        mobility = len(list(board.legal_moves))
        score += mobility if board.turn == chess.WHITE else -mobility
        return (score if board.turn == chess.WHITE else -score), None

    def _fallback_analyze(self, board: chess.Board) -> dict[str, Any]:
        """Shallow 2-ply tactical fallback when Stockfish binary is not installed."""
        if board.is_checkmate():
            return {"cp": -10_000, "mate": 0, "pv_uci": [], "best_move_uci": None}
        if board.is_stalemate() or board.is_insufficient_material():
            return {"cp": 0, "mate": None, "pv_uci": [], "best_move_uci": None}

        legal = list(board.legal_moves)
        scored_moves: list[tuple[int, chess.Move, chess.Move | None]] = []

        for mv in legal:
            b1 = board.copy()
            b1.push(mv)
            if b1.is_checkmate():
                return {"cp": 10_000, "mate": 1, "pv_uci": [mv.uci()], "best_move_uci": mv.uci()}
            # 1-ply opponent reply (best capture/check)
            opp_moves = list(b1.legal_moves)
            if not opp_moves:
                eval_cp, _ = self._fallback_static_cp(b1)
                scored_moves.append((-eval_cp, mv, None))
                continue

            worst_for_me = 10**9
            best_opp: chess.Move | None = None
            # Sample tactical replies first to keep fast
            priority_opp = [m for m in opp_moves if b1.is_capture(m) or b1.gives_check(m)] or opp_moves[:10]
            for om in priority_opp[:14]:
                b2 = b1.copy()
                b2.push(om)
                val, _ = self._fallback_static_cp(b2)
                if val < worst_for_me:
                    worst_for_me = val
                    best_opp = om
            scored_moves.append((worst_for_me, mv, best_opp))

        scored_moves.sort(key=lambda t: t[0], reverse=True)
        best_cp, best_mv, reply_mv = scored_moves[0]
        pv = [best_mv.uci()]
        if reply_mv:
            pv.append(reply_mv.uci())
        return {
            "cp": max(-9900, min(9900, int(best_cp))),
            "mate": None,
            "pv_uci": pv,
            "best_move_uci": best_mv.uci(),
        }

    def analyze(self, board: chess.Board, time_limit: float | None = None) -> dict[str, Any]:
        """Return evaluation from side-to-move perspective + PV + best move."""
        if board.is_game_over():
            if board.is_checkmate():
                return {"cp": -10_000, "mate": 0, "pv_uci": [], "best_move_uci": None, "engine": "terminal"}
            return {"cp": 0, "mate": None, "pv_uci": [], "best_move_uci": None, "engine": "terminal"}

        if self._engine is not None:
            cache_key = (
                board.board_fen(),
                board.turn,
                board.castling_rights,
                board.ep_square,
                board.halfmove_clock >= 90,
            )
            with self._lock:
                cached = self._eval_cache.get(cache_key)
                if cached is not None:
                    self._eval_cache.move_to_end(cache_key)
                    return dict(cached)
            limit = chess.engine.Limit(
                time=time_limit if time_limit is not None else STOCKFISH_TIME_LIMIT,
                depth=STOCKFISH_DEPTH,
            )
            with self._lock:
                try:
                    info = self._engine.analyse(board, limit)
                    score_pov = info["score"].pov(board.turn)
                    mate = score_pov.mate()
                    cp = score_pov.score(mate_score=10_000)
                    pv_moves = [m.uci() for m in (info.get("pv") or [])[:6]]
                    res = {
                        "cp": int(cp if cp is not None else 0),
                        "mate": int(mate) if mate is not None else None,
                        "pv_uci": pv_moves,
                        "best_move_uci": pv_moves[0] if pv_moves else None,
                        "engine": "stockfish",
                    }
                    self._eval_cache[cache_key] = res
                    self._eval_cache.move_to_end(cache_key)
                    if len(self._eval_cache) > self._cache_max:
                        self._eval_cache.popitem(last=False)
                    return dict(res)
                except Exception as exc:
                    logger.warning("Stockfish analyze error (%s); using fallback.", exc)

        fb = self._fallback_analyze(board)
        fb["engine"] = "heuristic_fallback"
        return fb


def create_app() -> Flask:
    app = Flask(__name__)
    secret = os.getenv("FLASK_SECRET_KEY", "").strip()
    if not secret:
        secret = secrets.token_hex(32)
        logger.warning("FLASK_SECRET_KEY not set; using ephemeral key (sessions reset on restart).")
    app.secret_key = secret
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV") == "production",
    )

    analyzer = CoachAnalysisEngine()
    bot_engine = PersonalizedBotEngine(
        model_path=os.getenv("ONNX_MODEL_PATH", "my_chess_bot.onnx"),
        vocab_path=os.getenv("VOCAB_PATH", "vocab.npz"),
        blunder_threshold_cp=BLUNDER_THRESHOLD_CP,
        sf_time_limit=STOCKFISH_TIME_LIMIT,
    )
    def _cleanup_engines() -> None:
        analyzer.close()
        bot_engine.close()

    app.extensions["analyzer"] = analyzer
    app.extensions["bot_engine"] = bot_engine
    app.extensions["cleanup"] = _cleanup_engines
    atexit.register(_cleanup_engines)

    # Track live game metadata for server-side Fair Play enforcement
    live_game_meta: dict[str, dict[str, Any]] = {}
    meta_lock = threading.Lock()
    active_seeks: dict[str, requests.Response] = {}
    seek_lock = threading.Lock()
    # Per-user isolated clone profiles so concurrent users never overwrite each other's bot
    user_profiles_cache: dict[str, dict[str, Any]] = {}
    profiles_cache_lock = threading.Lock()

    def _current_user_key() -> tuple[str, bool]:
        user = session.get("lichess_user") or {}
        if user.get("username"):
            return str(user["username"]), True
        gid = session.get("guest_id")
        if not gid:
            gid = f"guest-{secrets.token_hex(3)}"
            session["guest_id"] = gid
        return str(gid), False

    def _track(action: str, detail: str = "") -> None:
        uid, is_auth = _current_user_key()
        log_event(
            user_id=uid,
            action=action,
            is_authenticated=is_auth,
            user_agent=request.headers.get("User-Agent", ""),
            detail=detail,
        )

    def _get_session_profile() -> dict[str, Any] | None:
        user = session.get("lichess_user") or {}
        key = str(user.get("username") or session.get("guest_profile_key") or "").strip().lower()
        if key:
            with profiles_cache_lock:
                prof = user_profiles_cache.get(key)
            if prof is not None:
                return prof
            loaded = load_user_profile(key)
            if loaded:
                with profiles_cache_lock:
                    user_profiles_cache[key] = loaded
                return loaded
        return bot_engine.active_profile

    def _store_session_profile(profile: dict[str, Any]) -> None:
        user = session.get("lichess_user") or {}
        target_key = str(user.get("username") or profile.get("username") or "").strip().lower()
        if not user.get("username") and target_key:
            session["guest_profile_key"] = target_key
        if target_key:
            with profiles_cache_lock:
                user_profiles_cache[target_key] = profile
        bot_engine.set_user_profile(profile)

    def _is_admin_authorized(provided_key: str) -> tuple[bool, bool]:
        admin_key = os.getenv("ADMIN_KEY", "").strip()
        if not admin_key:
            return False, False
        if provided_key and secrets.compare_digest(provided_key, admin_key):
            return True, True
        return True, False

    def _lichess_headers() -> dict[str, str]:
        token = session.get("lichess_token")
        headers = {"User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _is_coach_allowed(
        is_live: bool,
        opponent_username: str | None = None,
        rated: bool = False,
        game_id: str | None = None,
    ) -> tuple[bool, str]:
        """Server-side Fair Play gate.

        Coaching/eval is permitted ONLY for:
        - Post-game review / local demo / bot sandbox (`is_live=False`)
        - Casual live games against `BOT_USERNAME` (`vas_ai_bot1`)
        """
        if not is_live:
            return True, "post_game_or_sandbox"

        if game_id:
            with meta_lock:
                meta = live_game_meta.get(game_id)
            if meta:
                if meta.get("status") not in (None, "started", "created"):
                    return True, "game_finished"
                opponent_username = meta.get("opponent") or opponent_username
                rated = bool(meta.get("rated", rated))

        if rated:
            return False, "rated_live_game"
        if opponent_username and opponent_username.strip().lower() == BOT_USERNAME.lower():
            return True, "casual_bot_game"
        return False, "live_human_game"

    def _white_perspective_cp(analysis: dict[str, Any], turn: chess.Color) -> int:
        cp = int(analysis["cp"])
        return cp if turn == chess.WHITE else -cp

    def _white_perspective_mate(analysis: dict[str, Any], turn: chess.Color) -> int | None:
        mate = analysis["mate"]
        if mate is None:
            return None
        return mate if turn == chess.WHITE else -mate

    def _extract_pgn_visual_meta(pgn_text: str) -> dict[str, Any]:
        """Compute final FEN, move count, and opening label for visual recap thumbnails."""
        if not pgn_text:
            return {"final_fen": chess.STARTING_FEN, "total_plies": 0, "move_count": 0}
        try:
            game = chess.pgn.read_game(io.StringIO(pgn_text))
            if game is None:
                return {"final_fen": chess.STARTING_FEN, "total_plies": 0, "move_count": 0}
            board = game.board()
            plies = 0
            last_uci = None
            for mv in game.mainline_moves():
                last_uci = mv.uci()
                board.push(mv)
                plies += 1
            return {
                "final_fen": board.fen(),
                "total_plies": plies,
                "move_count": (plies + 1) // 2,
                "last_move_uci": last_uci,
            }
        except Exception:
            return {"final_fen": chess.STARTING_FEN, "total_plies": 0, "move_count": 0}

    def _enrich_game_card(game_card: dict[str, Any]) -> dict[str, Any]:
        meta = _extract_pgn_visual_meta(game_card.get("pgn", ""))
        return {**game_card, **meta}

    def _activate_profile_for_user(username: str, access_token: str | None = None, refresh: bool = False) -> None:
        if not username:
            return
        if not refresh:
            cached = load_user_profile(username)
            if cached:
                bot_engine.set_user_profile(cached)
                return
        try:
            profile = fetch_and_build_profile(username=username, max_games=80, access_token=access_token)
            if profile.get("games_analyzed", 0) > 0:
                bot_engine.set_user_profile(profile)
        except Exception as exc:
            logger.warning("Background style training failed for %s: %s", username, exc)

    def _format_lichess_game(item: dict[str, Any], viewer_username: str) -> dict[str, Any]:
        players = item.get("players", {})
        white_p = players.get("white", {})
        black_p = players.get("black", {})
        white_name = (white_p.get("user") or {}).get("name") or white_p.get("name") or "Anonymous"
        black_name = (black_p.get("user") or {}).get("name") or black_p.get("name") or "Anonymous"
        opening = (item.get("opening") or {}).get("name") or "Standard Chess"
        speed = item.get("speed") or "rapid"
        clock = item.get("clock") or {}
        if clock.get("initial") is not None:
            mins = clock["initial"] // 60
            inc = clock.get("increment", 0)
            perf = f"{speed.title()} {mins}+{inc}"
        else:
            perf = speed.title()
        created_ms = item.get("lastMoveAt") or item.get("createdAt")
        if created_ms:
            dt = datetime.fromtimestamp(created_ms / 1000.0, tz=timezone.utc)
            date_str = dt.strftime("%d/%m/%Y %H:%M")
        else:
            date_str = "Πρόσφατα"
        opponent = black_name if white_name.lower() == viewer_username.lower() else white_name
        pgn_text = (item.get("pgn") or "").strip()
        moves_san = (item.get("moves") or "").strip()
        # Fallback: if Lichess omitted/truncated `pgn`, reconstruct a clean PGN from `moves`
        if moves_san:
            pgn_meta = _extract_pgn_visual_meta(pgn_text)
            raw_move_count = len(moves_san.split())
            if pgn_meta.get("total_plies", 0) < raw_move_count:
                headers = [
                    f'[White "{white_name}"]',
                    f'[Black "{black_name}"]',
                    f'[Opening "{opening}"]',
                ]
                rebuilt: list[str] = []
                tokens = moves_san.split()
                for i in range(0, len(tokens), 2):
                    num = i // 2 + 1
                    w_mv = tokens[i]
                    b_mv = tokens[i + 1] if i + 1 < len(tokens) else ""
                    rebuilt.append(f"{num}. {w_mv} {b_mv}".strip())
                pgn_text = "\n".join(headers) + "\n\n" + " ".join(rebuilt)
        return {
            "id": item.get("id", ""),
            "title": f"{white_name} vs {black_name}",
            "white": white_name,
            "black": black_name,
            "whiteRating": white_p.get("rating"),
            "blackRating": black_p.get("rating"),
            "opponent": opponent,
            "speed": speed,
            "perf": perf,
            "rated": bool(item.get("rated", False)),
            "status": item.get("status", "finished"),
            "winner": item.get("winner"),
            "opening": opening,
            "date": date_str,
            "created_at_ms": int(item.get("createdAt") or created_ms or 0) or None,
            "pgn": pgn_text,
            "moves": moves_san,
            "source": "lichess",
        }

    # --- Views ---

    @app.route("/")
    def index() -> str:
        user = session.get("lichess_user")
        _track("page_view")
        show_train_prompt = bool(session.pop("show_train_prompt", False))
        # Cache-bust static assets whenever files are updated locally
        try:
            css_v = int(os.path.getmtime(os.path.join(app.static_folder or "static", "styles.css")))
            js_v = int(os.path.getmtime(os.path.join(app.static_folder or "static", "app.js")))
            asset_version = max(css_v, js_v)
        except OSError:
            asset_version = int(time.time())
        return render_template(
            "index.html",
            bot_username=BOT_USERNAME,
            target_username=TARGET_USERNAME,
            user=user,
            show_train_prompt=show_train_prompt,
            asset_version=asset_version,
            has_active_profile=_get_session_profile() is not None,
        )

    @app.route("/admin")
    def admin_dashboard() -> str:
        provided = (request.args.get("key") or request.headers.get("X-Admin-Key") or "").strip()
        configured, authorized = _is_admin_authorized(provided)
        return render_template(
            "admin.html",
            configured=configured,
            authorized=authorized,
            admin_key=provided if authorized else "",
        )

    @app.route("/api/admin/stats")
    def api_admin_stats() -> Response:
        provided = (request.args.get("key") or request.headers.get("X-Admin-Key") or "").strip()
        configured, authorized = _is_admin_authorized(provided)
        if not configured:
            return jsonify({"error": "ADMIN_KEY is not configured on the server."}), 403
        if not authorized:
            return jsonify({"error": "Unauthorized"}), 401
        return jsonify(get_stats_summary())

    @app.route("/privacy")
    def privacy() -> str:
        return render_template("privacy.html")

    @app.route("/sw.js")
    def service_worker() -> Response:
        resp = app.send_static_file("sw.js")
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        resp.mimetype = "application/javascript"
        return resp

    @app.route("/.well-known/assetlinks.json")
    def assetlinks() -> Response:
        pkg = os.getenv("ANDROID_PACKAGE_NAME", "").strip()
        raw_fps = os.getenv("ANDROID_SHA256_FINGERPRINT", "").strip()
        fps = [fp.strip() for fp in raw_fps.split(",") if fp.strip()]
        if not pkg or not fps:
            return jsonify([])
        return jsonify(
            [
                {
                    "relation": ["delegate_permission/common.handle_all_urls"],
                    "target": {
                        "namespace": "android_app",
                        "package_name": pkg,
                        "sha256_cert_fingerprints": fps,
                    },
                }
            ]
        )

    # In-memory BYO Gemini API key store (never written to disk, logs, or client cookies)
    user_gemini_keys: dict[str, str] = {}
    user_gemini_lock = threading.Lock()

    def _get_session_gemini_key() -> str:
        kid = session.get("gemini_key_id")
        if not kid:
            return ""
        with user_gemini_lock:
            return user_gemini_keys.get(kid, "")

    def _resolve_gemini_key_and_guard() -> tuple[str, bool, dict[str, Any]]:
        """Return (api_key, is_user_key, quota_status).

        Starts token-free by default: only uses the user's own session key unless
        ALLOW_SERVER_GEMINI=1 is explicitly set in the environment (still capped at 1/3).
        """
        quota = get_llm_quota_status()
        user_key = _get_session_gemini_key()
        if user_key:
            return user_key, True, quota
        allow_server = os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1"
        if not allow_server:
            return "", False, quota
        server_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not server_key:
            return "", False, quota
        if quota["guard_triggered"]:
            return "", False, quota
        return server_key, False, quota

    def _quota_warning_message(quota: dict[str, Any]) -> str:
        return (
            f"Δικλείδα ασφαλείας tokens: φτάσαμε στο όριο του 1/3 του δωρεάν ημερήσιου Gemini "
            f"({quota['tokens_24h']:,}/{quota['token_guard_limit']:,} tokens, "
            f"{quota['requests_24h']}/{quota['request_guard_limit']} κλήσεις). "
            "Το server Gemini απενεργοποιήθηκε αυτόματα για να αποφευχθεί χρέωση. "
            "Εισήγαγε το δικό σου δωρεάν Gemini API key για να συνεχίσεις με AI σχολιασμό."
        )

    @app.route("/api/llm/quota")
    def api_llm_quota() -> Response:
        quota = get_llm_quota_status()
        has_user_key = bool(_get_session_gemini_key())
        allow_server = os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1"
        server_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
        server_active = allow_server and server_configured and not quota["guard_triggered"]
        return jsonify(
            {
                "quota": quota,
                "has_user_key": has_user_key,
                "server_gemini_enabled": allow_server,
                "server_key_configured": server_configured,
                "active_mode": "user_key"
                if has_user_key
                else ("server_key" if server_active else "free_local"),
                "message": _quota_warning_message(quota)
                if (allow_server and server_configured and quota["guard_triggered"] and not has_user_key)
                else None,
            }
        )

    @app.route("/api/llm/user-key", methods=["POST"])
    def api_llm_set_user_key() -> Response:
        data = request.get_json(silent=True) or {}
        raw_key = str(data.get("api_key") or "").strip()
        if len(raw_key) < 20 or " " in raw_key:
            return jsonify({"error": "Μη έγκυρη μορφή Gemini API key (πρέπει να ξεκινά συνήθως με AIza...)."}), 400
        kid = session.get("gemini_key_id") or secrets.token_urlsafe(16)
        session["gemini_key_id"] = kid
        with user_gemini_lock:
            user_gemini_keys[kid] = raw_key
        _track("set_user_gemini_key", "byo_key")
        return jsonify({"ok": True, "has_user_key": True, "message": "Το προσωπικό σου Gemini API key ενεργοποιήθηκε (μόνο στη μνήμη για την τρέχουσα συνεδρία)."})

    @app.route("/api/llm/user-key", methods=["DELETE"])
    def api_llm_clear_user_key() -> Response:
        kid = session.pop("gemini_key_id", None)
        if kid:
            with user_gemini_lock:
                user_gemini_keys.pop(kid, None)
        return jsonify({"ok": True, "has_user_key": False, "message": "Το προσωπικό Gemini API key αφαιρέθηκε."})

    @app.route("/api/health")
    def api_health() -> Response:
        sf_name = None
        if analyzer._engine is not None:
            try:
                sf_name = (analyzer._engine.id or {}).get("name")
            except Exception:
                sf_name = None
        return jsonify(
            {
                "status": "ok",
                "bot_username": BOT_USERNAME,
                "target_username": bot_engine.target_username,
                "stockfish_available": analyzer.has_stockfish,
                "stockfish_path": analyzer.stockfish_path,
                "stockfish_version": sf_name,
                "onnx_loaded": bot_engine.has_onnx,
                "onnx_model_path": str(bot_engine.model_path),
                "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
                "server_gemini_enabled": os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1",
                "user_gemini_configured": bool(_get_session_gemini_key()),
                "llm_quota": get_llm_quota_status(),
                "gemini_model": os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
                "blunder_threshold_cp": BLUNDER_THRESHOLD_CP,
                "oauth_client_id": LICHESS_CLIENT_ID,
                "authenticated": bool(session.get("lichess_token")),
                "active_profile": summarize_profile(_get_session_profile()),
                "opening_db": get_opening_db_stats(),
            }
        )

    @app.route("/api/bot/profile")
    def api_bot_profile() -> Response:
        active = _get_session_profile()
        return jsonify(
            {
                "bot_username": BOT_USERNAME,
                "onnx_loaded": bot_engine.has_onnx,
                "target_username": (active or {}).get("username") or bot_engine.target_username,
                "profile": summarize_profile(active),
            }
        )

    @app.route("/api/puzzles")
    def api_get_puzzles() -> Response:
        """Return cached puzzles generated from the user's trained bot games (instant)."""
        profile = _get_session_profile()
        if profile and profile.get("puzzles"):
            return jsonify(
                {
                    "ok": True,
                    "source": "trained_games",
                    "username": profile.get("username"),
                    "puzzles": profile["puzzles"],
                    "candidates_available": len(profile.get("puzzle_candidates") or []),
                }
            )
        return jsonify(
            {
                "ok": True,
                "source": "trained_games" if profile else "demo",
                "username": (profile or {}).get("username"),
                "puzzles": [],
                "needs_generation": True,
                "candidates_available": len((profile or {}).get("puzzle_candidates") or []),
            }
        )

    @app.route("/api/puzzles/generate", methods=["POST"])
    def api_generate_puzzles() -> Response:
        """Extract personalized tactical puzzles from the user's trained games using Stockfish."""
        data = request.get_json(silent=True) or {}
        max_puzzles = max(3, min(20, int(data.get("max_puzzles", 12))))
        if not analyzer.has_stockfish:
            return jsonify({"error": "Απαιτείται Stockfish για την παραγωγή γρίφων."}), 503

        profile = _get_session_profile()
        puzzles: list[dict[str, Any]] = []
        source = "demo"
        username = (profile or {}).get("username") or ((session.get("lichess_user") or {}).get("username") or "")

        if profile and (profile.get("puzzle_candidates") or []):
            puzzles = extract_puzzles_from_candidates(
                profile["puzzle_candidates"],
                engine=analyzer._engine,
                lock=analyzer._lock,
                max_puzzles=max_puzzles,
            )
            source = "trained_games"
            if puzzles:
                profile["puzzles"] = puzzles
                try:
                    save_user_profile(profile)
                except Exception:
                    pass
                _store_session_profile(profile)

        # Backward compat: older trained profiles without saved puzzle_candidates -> fetch from Lichess
        if not puzzles and username:
            try:
                tok = session.get("lichess_token")
                headers = {"Accept": "application/x-chess-pgn"}
                if tok:
                    headers["Authorization"] = f"Bearer {tok}"
                resp = requests.get(
                    f"{LICHESS_API}/api/games/user/{username}",
                    params={"max": 25, "opening": "true", "pgnInJson": "false"},
                    headers=headers,
                    timeout=18,
                )
                if resp.ok and resp.text.strip():
                    puzzles = extract_puzzles_from_pgns(
                        [resp.text],
                        username=username,
                        engine=analyzer._engine,
                        lock=analyzer._lock,
                        max_puzzles=max_puzzles,
                    )
                    source = "lichess_recent"
                    if puzzles and profile:
                        profile["puzzles"] = puzzles
                        try:
                            save_user_profile(profile)
                        except Exception:
                            pass
                        _store_session_profile(profile)
            except requests.RequestException:
                pass

        # Guest / fallback: generate sample tactical puzzles from curated DEMO_GAMES
        if not puzzles:
            demo_pgns = [g["pgn"] for g in DEMO_GAMES if g.get("pgn")]
            puzzles = extract_puzzles_from_pgns(
                demo_pgns,
                username="",
                engine=analyzer._engine,
                lock=analyzer._lock,
                max_puzzles=min(max_puzzles, 8),
                min_drop_cp=110,
            )
            source = "demo"

        _track("puzzles_generate", f"{source}:{len(puzzles)}")
        return jsonify(
            {
                "ok": True,
                "source": source,
                "username": username or None,
                "count": len(puzzles),
                "puzzles": puzzles,
            }
        )

    @app.route("/api/bot/train-profile", methods=["POST"])
    def api_bot_train_profile() -> Response:
        data = request.get_json(silent=True) or {}
        user = session.get("lichess_user") or {}
        username = str(data.get("username") or user.get("username") or "").strip()
        merge = bool(data.get("merge", False))
        perf_types = data.get("perf_types")
        if isinstance(perf_types, list):
            perf_types = [str(p).strip() for p in perf_types if str(p).strip()]
        else:
            perf_types = None

        # Mode A: Specific games (selected Recap cards, pasted/uploaded PGNs, or Lichess game IDs)
        selected_pgns = [str(p) for p in (data.get("pgns") or []) if str(p).strip()]
        raw_pgn_text = str(data.get("pgn_text") or "").strip()
        if raw_pgn_text:
            selected_pgns.append(raw_pgn_text)
        game_ids = [str(g).strip() for g in (data.get("game_ids") or []) if str(g).strip()]

        try:
            if selected_pgns or game_ids:
                if game_ids:
                    fetched = fetch_specific_game_pgns(game_ids, access_token=session.get("lichess_token"))
                    selected_pgns.extend(fetched)
                if not selected_pgns:
                    return jsonify({"error": "Δεν βρέθηκαν έγκυρες παρτίδες στα επιλεγμένα IDs / PGN."}), 400
                profile = build_profile_from_pgns(
                    selected_pgns,
                    username=username or "custom",
                    learn_both_if_unmatched=True,
                )
                if profile["games_analyzed"] == 0:
                    return jsonify({"error": "Δεν βρέθηκαν έγκυρες standard παρτίδες στα δοσμένα PGN."}), 400
                if bool(data.get("run_stockfish_eval", True)) and analyzer.has_stockfish:
                    profile = evaluate_profile_with_stockfish(
                        profile,
                        engine=analyzer._engine,
                        lock=analyzer._lock,
                        time_limit=0.05,
                    )
                else:
                    profile.pop("_eval_samples", None)
                existing = _get_session_profile()
                if merge and existing:
                    profile = merge_profiles(existing, profile)
                save_user_profile({k: v for k, v in profile.items() if not k.startswith("_")})
                _store_session_profile(profile)
                _track("train_profile", f"specific:{profile['games_analyzed']}")
                return jsonify(
                    {
                        "ok": True,
                        "mode": "specific_games",
                        "message": (
                            f"Το bot εκπαιδεύτηκε σε {profile['games_analyzed']} συγκεκριμένες παρτίδες "
                            f"({profile['positions_indexed']} θέσεις)!"
                        ),
                        "profile": summarize_profile(profile),
                    }
                )

            # Mode B: Recent games from Lichess API for a username (filtered by perf_types!)
            if not username:
                return (
                    jsonify(
                        {
                            "error": (
                                "Κάνε Login with Lichess, δώσε Lichess username, "
                                "ή επίλεξε συγκεκριμένες παρτίδες / PGN."
                            )
                        }
                    ),
                    400,
                )
            max_games = min(200, max(10, int(data.get("max_games", 80))))
            profile = fetch_and_build_profile(
                username=username,
                max_games=max_games,
                access_token=session.get("lichess_token"),
                perf_types=perf_types,
            )
            if profile["games_analyzed"] == 0:
                return jsonify({"error": f"Δεν βρέθηκαν standard παρτίδες για το @{username} στους επιλεγμένους ρυθμούς."}), 404
            if bool(data.get("run_stockfish_eval", True)) and analyzer.has_stockfish:
                profile = evaluate_profile_with_stockfish(
                    profile,
                    engine=analyzer._engine,
                    lock=analyzer._lock,
                    time_limit=0.05,
                )
            else:
                profile.pop("_eval_samples", None)
            save_user_profile({k: v for k, v in profile.items() if not k.startswith("_")})
            _store_session_profile(profile)
            perfs_lbl = ",".join(profile.get("perf_types") or [])
            _track("train_profile", f"recent:{profile['games_analyzed']}:{perfs_lbl}")
            return jsonify(
                {
                    "ok": True,
                    "mode": "recent_games",
                    "message": (
                        f"Το bot εκπαιδεύτηκε σε {profile['games_analyzed']} πρόσφατες παρτίδες "
                        f"({profile['positions_indexed']} θέσεις) του @{username}!"
                    ),
                    "profile": summarize_profile(profile),
                }
            )
        except Exception as exc:
            logger.error("Profile training error for %s: %s", username, exc)
            return jsonify({"error": f"Αποτυχία εκπαίδευσης: {exc}"}), 502

    # --- Lichess OAuth2 PKCE ---

    @app.route("/auth/login")
    def auth_login() -> Response:
        verifier, challenge = generate_pkce_pair()
        state = generate_state()
        session["oauth_verifier"] = verifier
        session["oauth_state"] = state
        redirect_uri = os.getenv("LICHESS_REDIRECT_URI") or url_for("auth_callback", _external=True)
        session["oauth_redirect_uri"] = redirect_uri
        auth_url = build_authorization_url(
            client_id=LICHESS_CLIENT_ID,
            redirect_uri=redirect_uri,
            code_challenge=challenge,
            state=state,
            scope=DEFAULT_SCOPES,
        )
        return redirect(auth_url)

    @app.route("/auth/callback")
    def auth_callback() -> Response:
        error = request.args.get("error")
        if error:
            return redirect(f"/?auth_error={error}")

        code = request.args.get("code")
        state = request.args.get("state")
        expected_state = session.pop("oauth_state", None)
        verifier = session.pop("oauth_verifier", None)
        redirect_uri = session.pop("oauth_redirect_uri", url_for("auth_callback", _external=True))

        if not code or not state or state != expected_state or not verifier:
            return redirect("/?auth_error=invalid_state")

        try:
            token_data = exchange_code_for_token(
                client_id=LICHESS_CLIENT_ID,
                code=code,
                redirect_uri=redirect_uri,
                code_verifier=verifier,
            )
            access_token = token_data["access_token"]
            profile = fetch_account_profile(access_token)
            session["lichess_token"] = access_token
            session["lichess_user"] = {
                "id": profile.get("id"),
                "username": profile.get("username"),
                "perfs": {
                    k: v.get("rating")
                    for k, v in (profile.get("perfs") or {}).items()
                    if isinstance(v, dict) and v.get("rating")
                },
            }
            # Load cached profile if already built; always prompt explicit training choice post-login
            logged_in_name = profile.get("username") or ""
            if logged_in_name:
                cached = load_user_profile(logged_in_name)
                if cached:
                    with profiles_cache_lock:
                        user_profiles_cache[logged_in_name.lower()] = cached
            _track("login", logged_in_name)
            session["show_train_prompt"] = True
            return redirect("/?auth=ok")
        except Exception as exc:
            logger.error("OAuth callback error: %s", exc)
            return redirect("/?auth_error=token_exchange_failed")

    @app.route("/auth/logout", methods=["POST"])
    def auth_logout() -> Response:
        token = session.pop("lichess_token", None)
        session.pop("lichess_user", None)
        if token:
            revoke_token(token)
        return jsonify({"ok": True})

    @app.route("/api/me")
    def api_me() -> Response:
        user = session.get("lichess_user")
        return jsonify(
            {
                "authenticated": bool(session.get("lichess_token") and user),
                "user": user,
                "bot_username": BOT_USERNAME,
            }
        )

    # --- Human Pairing & Play vs Bot (Lichess Board API) ---

    @app.route("/api/seek", methods=["POST"])
    def api_seek() -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Απαιτείται σύνδεση με Lichess (Login with Lichess) για τυχαίο ζευγάρωμα."}), 401

        data = request.get_json(silent=True) or {}
        time_minutes = int(data.get("time", 10))
        increment = int(data.get("increment", 0))
        rated = bool(data.get("rated", False))
        color = str(data.get("color", "random"))

        # Lichess Board API rule: random seek only supports Rapid/Classical (estimated >= 480s)
        estimated_seconds = time_minutes * 60 + 40 * increment
        if estimated_seconds < 480:
            return (
                jsonify(
                    {
                        "error": (
                            "Το Lichess Board API υποστηρίζει τυχαίο ζευγάρωμα μόνο για Rapid ή Classical "
                            "(π.χ. 10+0, 10+5, 15+10). Για Blitz/Bullet χρησιμοποίησε «Πρόκληση Φίλου»."
                        )
                    }
                ),
                400,
            )

        payload = {
            "rated": "true" if rated else "false",
            "time": str(time_minutes),
            "increment": str(increment),
            "variant": "standard",
            "color": color if color in ("white", "black", "random") else "random",
        }
        token = session.get("lichess_token", "")
        user_id = str((session.get("lichess_user") or {}).get("id") or token[:12])
        headers = _lichess_headers()

        # Lichess cancels /api/board/seek immediately if the HTTP stream is closed!
        # Keep it open in a daemon thread until a game starts or the user cancels.
        with seek_lock:
            old_resp = active_seeks.pop(user_id, None)
            if old_resp is not None:
                try:
                    old_resp.close()
                except Exception:
                    pass

        ready_event = threading.Event()
        seek_error: dict[str, Any] = {}

        def _hold_seek() -> None:
            try:
                resp = requests.post(
                    f"{LICHESS_API}/api/board/seek",
                    headers=headers,
                    data=payload,
                    stream=True,
                    timeout=180,
                )
                if resp.status_code != 200:
                    seek_error["status"] = resp.status_code
                    seek_error["message"] = f"Σφάλμα Lichess ({resp.status_code}): {resp.text[:240]}"
                    ready_event.set()
                    return
                with seek_lock:
                    active_seeks[user_id] = resp
                ready_event.set()
                # Keep reading until Lichess matches a game and closes the stream
                for _line in resp.iter_lines():
                    pass
            except requests.RequestException as exc:
                if not ready_event.is_set():
                    seek_error["status"] = 502
                    seek_error["message"] = f"Αδυναμία επικοινωνίας με Lichess: {exc}"
                    ready_event.set()
            finally:
                with seek_lock:
                    active_seeks.pop(user_id, None)

        threading.Thread(target=_hold_seek, daemon=True).start()
        ready_event.wait(timeout=5.0)
        if seek_error:
            return jsonify({"error": seek_error["message"]}), int(seek_error.get("status", 502))

        return jsonify(
            {
                "ok": True,
                "message": "Η αναζήτηση παρτίδας είναι ενεργή! Μόλις βρεθεί αντίπαλος, η παρτίδα θα ανοίξει αυτόματα στη σκακιέρα.",
                "time": time_minutes,
                "increment": increment,
                "rated": rated,
            }
        )

    @app.route("/api/challenge-player", methods=["POST"])
    def api_challenge_player() -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Απαιτείται σύνδεση με Lichess για άμεση πρόκληση."}), 401

        data = request.get_json(silent=True) or {}
        username = str(data.get("username", "")).strip()
        if not username:
            return jsonify({"error": "Εισήγαγε το Lichess username του αντιπάλου."}), 400

        clock_limit = max(15, int(data.get("time", 5)) * 60)
        clock_inc = max(0, int(data.get("increment", 3)))
        rated = bool(data.get("rated", False))
        color = str(data.get("color", "random"))

        payload = {
            "rated": "true" if rated else "false",
            "clock.limit": str(clock_limit),
            "clock.increment": str(clock_inc),
            "variant": "standard",
            "color": color if color in ("white", "black", "random") else "random",
        }
        try:
            resp = requests.post(
                f"{LICHESS_API}/api/challenge/{username}",
                headers=_lichess_headers(),
                data=payload,
                timeout=15,
            )
            if resp.status_code not in (200, 201):
                return jsonify({"error": f"Η πρόκληση απέτυχε ({resp.status_code}): {resp.text[:240]}"}), resp.status_code

            body = resp.json()
            game_id = (body.get("challenge") or {}).get("id") or body.get("id")
            if game_id:
                with meta_lock:
                    live_game_meta[game_id] = {
                        "opponent": username,
                        "rated": rated,
                        "status": "created",
                    }
            return jsonify({"ok": True, "game_id": game_id, "challenge": body})
        except requests.RequestException as exc:
            return jsonify({"error": f"Σφάλμα δικτύου Lichess: {exc}"}), 502

    @app.route("/api/play-bot", methods=["POST"])
    def api_play_bot() -> Response:
        data = request.get_json(silent=True) or {}
        color = str(data.get("color", "white"))
        if color not in ("white", "black", "random"):
            color = "white"

        # Automatically cancel any pending Lichess random seek when switching to Bot mode
        token = session.get("lichess_token", "")
        if token:
            user_id = str((session.get("lichess_user") or {}).get("id") or token[:12])
            with seek_lock:
                old_resp = active_seeks.pop(user_id, None)
                if old_resp is not None:
                    try:
                        old_resp.close()
                    except Exception:
                        pass

        # Only challenge external Lichess @BOT_USERNAME if explicitly requested AND bot worker is configured
        want_external = data.get("mode") == "lichess_bot" and bool(os.getenv("LICHESS_BOT_TOKEN", "").strip())
        if want_external and token:
            payload = {
                "rated": "false",
                "clock.limit": str(int(data.get("time", 10)) * 60),
                "clock.increment": str(int(data.get("increment", 5))),
                "variant": "standard",
                "color": color,
            }
            try:
                resp = requests.post(
                    f"{LICHESS_API}/api/challenge/{BOT_USERNAME}",
                    headers=_lichess_headers(),
                    data=payload,
                    timeout=15,
                )
                if resp.status_code in (200, 201):
                    body = resp.json()
                    game_id = (body.get("challenge") or {}).get("id") or body.get("id")
                    if game_id:
                        with meta_lock:
                            live_game_meta[game_id] = {
                                "opponent": BOT_USERNAME,
                                "rated": False,
                                "status": "created",
                            }
                    return jsonify(
                        {
                            "ok": True,
                            "mode": "lichess_bot",
                            "game_id": game_id,
                            "bot_username": BOT_USERNAME,
                            "color": color,
                        }
                    )
            except requests.RequestException as exc:
                logger.warning("Lichess bot challenge failed (%s), falling back to local sandbox.", exc)

        # Fallback: instant local browser game against ONNX/heuristic bot with full live AI Coach
        assigned_color = color
        if assigned_color == "random":
            assigned_color = secrets.choice(["white", "black"])
        active_prof = _get_session_profile()
        _track("play_bot", "local_sandbox")
        return jsonify(
            {
                "ok": True,
                "mode": "local_sandbox",
                "bot_username": BOT_USERNAME,
                "clone_style": (active_prof or {}).get("username") or bot_engine.target_username,
                "onnx_active": bot_engine.has_onnx,
                "profile_active": active_prof is not None,
                "profile_summary": summarize_profile(active_prof),
                "color": assigned_color,
            }
        )

    @app.route("/api/account/playing")
    def api_account_playing() -> Response:
        if not session.get("lichess_token"):
            return jsonify({"nowPlaying": []})
        try:
            resp = requests.get(
                f"{LICHESS_API}/api/account/playing",
                headers=_lichess_headers(),
                timeout=12,
            )
            if resp.status_code != 200:
                return jsonify({"nowPlaying": []})
            return jsonify(resp.json())
        except requests.RequestException:
            return jsonify({"nowPlaying": []})

    @app.route("/api/stream/event")
    def api_stream_event() -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Unauthorized"}), 401

        headers = _lichess_headers()

        def generate():
            try:
                with requests.get(
                    f"{LICHESS_API}/api/stream/event",
                    headers=headers,
                    stream=True,
                    timeout=90,
                ) as upstream:
                    if upstream.status_code != 200:
                        yield f"data: {json.dumps({'type': 'error', 'status': upstream.status_code})}\n\n"
                        return
                    for line in upstream.iter_lines(decode_unicode=True):
                        if not line:
                            yield ": keepalive\n\n"
                            continue
                        yield f"data: {line}\n\n"
            except requests.RequestException as exc:
                yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        return Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/board/sync-moves", methods=["POST"])
    def api_board_sync_moves() -> Response:
        """Replay Lichess UCI moves via python-chess for 100% accurate board state, legal moves, and PGN."""
        data = request.get_json(silent=True) or {}
        initial_fen = str(data.get("initial_fen") or "startpos").strip()
        moves_str = str(data.get("moves") or "").strip()

        board = chess.Board() if (not initial_fen or initial_fen == "startpos") else chess.Board(initial_fen)
        pgn_game = chess.pgn.Game()
        if initial_fen and initial_fen != "startpos":
            pgn_game.setup(board)
        node: chess.pgn.GameNode = pgn_game

        steps: list[dict[str, Any]] = [
            {"ply": 0, "fen": board.fen(), "san": "Έναρξη", "uci": None}
        ]
        last_move_obj: dict[str, str] | None = None

        if moves_str:
            for idx, uci in enumerate(moves_str.split(), start=1):
                try:
                    mv = chess.Move.from_uci(uci)
                    if mv not in board.legal_moves:
                        break
                    san = board.san(mv)
                    board.push(mv)
                    node = node.add_variation(mv)
                    last_move_obj = {"from": uci[:2], "to": uci[2:4], "uci": uci, "san": san}
                    steps.append({"ply": idx, "fen": board.fen(), "san": san, "uci": uci})
                except ValueError:
                    break

        legal_by_from: dict[str, list[str]] = {}
        for mv in board.legal_moves:
            legal_by_from.setdefault(chess.square_name(mv.from_square), []).append(chess.square_name(mv.to_square))

        return jsonify(
            {
                "fen": board.fen(),
                "turn": "white" if board.turn == chess.WHITE else "black",
                "in_check": board.is_check(),
                "is_checkmate": board.is_checkmate(),
                "game_over": board.is_game_over(),
                "last_move": last_move_obj,
                "legal": legal_by_from,
                "steps": steps,
                "pgn": str(pgn_game),
            }
        )

    @app.route("/api/board/game/stream/<game_id>")
    def api_board_game_stream(game_id: str) -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Unauthorized"}), 401

        def generate():
            try:
                with requests.get(
                    f"{LICHESS_API}/api/board/game/stream/{game_id}",
                    headers=_lichess_headers(),
                    stream=True,
                    timeout=90,
                ) as upstream:
                    if upstream.status_code != 200:
                        yield f"data: {json.dumps({'type': 'error', 'status': upstream.status_code})}\n\n"
                        return

                    me_id = ((session.get("lichess_user") or {}).get("id") or "").lower()
                    for line in upstream.iter_lines(decode_unicode=True):
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                            if event.get("type") == "gameFull":
                                white = event.get("white") or {}
                                black = event.get("black") or {}
                                white_id = (white.get("id") or "").lower()
                                opp = black.get("name") or black.get("id") if white_id == me_id else white.get("name") or white.get("id")
                                rated = bool(event.get("rated", False))
                                status = (event.get("state") or {}).get("status", "started")
                                with meta_lock:
                                    live_game_meta[game_id] = {
                                        "opponent": opp,
                                        "rated": rated,
                                        "status": status,
                                    }
                                allowed, reason = _is_coach_allowed(True, opp, rated, game_id)
                                event["coach_allowed"] = allowed
                                event["fair_play_reason"] = reason
                                event["my_color"] = "white" if white_id == me_id else "black"
                                event["opponent_name"] = opp
                            elif event.get("type") == "gameState":
                                status = event.get("status", "started")
                                with meta_lock:
                                    if game_id in live_game_meta:
                                        live_game_meta[game_id]["status"] = status
                                allowed, reason = _is_coach_allowed(True, game_id=game_id)
                                event["coach_allowed"] = allowed
                                event["fair_play_reason"] = reason
                            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                        except ValueError:
                            continue
            except requests.RequestException as exc:
                yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        return Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/board/game/<game_id>/move/<uci>", methods=["POST"])
    def api_board_move(game_id: str, uci: str) -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Unauthorized"}), 401
        resp = requests.post(
            f"{LICHESS_API}/api/board/game/{game_id}/move/{uci}",
            headers=_lichess_headers(),
            timeout=15,
        )
        return jsonify({"ok": resp.status_code == 200, "status": resp.status_code, "body": resp.text}), resp.status_code

    @app.route("/api/board/game/<game_id>/resign", methods=["POST"])
    def api_board_resign(game_id: str) -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Unauthorized"}), 401
        resp = requests.post(f"{LICHESS_API}/api/board/game/{game_id}/resign", headers=_lichess_headers(), timeout=15)
        return jsonify({"ok": resp.status_code == 200}), resp.status_code

    @app.route("/api/board/game/<game_id>/draw/<accept>", methods=["POST"])
    def api_board_draw(game_id: str, accept: str) -> Response:
        if not session.get("lichess_token"):
            return jsonify({"error": "Unauthorized"}), 401
        flag = "true" if accept.lower() in ("yes", "true", "1") else "false"
        resp = requests.post(
            f"{LICHESS_API}/api/board/game/{game_id}/draw/{flag}",
            headers=_lichess_headers(),
            timeout=15,
        )
        return jsonify({"ok": resp.status_code == 200}), resp.status_code

    # --- Local Bot Sandbox Move (100% FIDE rules via python-chess) ---

    @app.route("/api/sandbox/legal", methods=["POST"])
    def api_sandbox_legal() -> Response:
        data = request.get_json(silent=True) or {}
        fen = str(data.get("fen", chess.STARTING_FEN))
        try:
            board = chess.Board(fen)
        except ValueError:
            return jsonify({"error": "Μη έγκυρο FEN."}), 400
        moves_by_from: dict[str, list[str]] = {}
        for mv in board.legal_moves:
            src = chess.square_name(mv.from_square)
            dst = chess.square_name(mv.to_square)
            moves_by_from.setdefault(src, []).append(dst)
        return jsonify(
            {
                "fen": board.fen(),
                "turn": "white" if board.turn == chess.WHITE else "black",
                "in_check": board.is_check(),
                "game_over": board.is_game_over(),
                "result": board.result() if board.is_game_over() else None,
                "legal": moves_by_from,
            }
        )

    @app.route("/api/sandbox/move", methods=["POST"])
    def api_sandbox_move() -> Response:
        data = request.get_json(silent=True) or {}
        fen = str(data.get("fen", chess.STARTING_FEN))
        uci = str(data.get("uci", "")).strip()
        try:
            board = chess.Board(fen)
            move = chess.Move.from_uci(uci)
        except ValueError:
            return jsonify({"error": "Μη έγκυρο FEN ή κίνηση."}), 400

        if move not in board.legal_moves:
            # Check if promotion piece was omitted
            promo_try = chess.Move.from_uci(uci + "q") if len(uci) == 4 else None
            if promo_try and promo_try in board.legal_moves:
                return jsonify({"needs_promotion": True}), 200
            return jsonify({"error": "Παράνομη κίνηση."}), 400

        san = board.san(move)
        board.push(move)
        return jsonify(
            {
                "ok": True,
                "fen_before": fen,
                "fen": board.fen(),
                "uci": move.uci(),
                "san": san,
                "turn": "white" if board.turn == chess.WHITE else "black",
                "in_check": board.is_check(),
                "game_over": board.is_game_over(),
                "result": board.result() if board.is_game_over() else None,
                "is_checkmate": board.is_checkmate(),
                "is_stalemate": board.is_stalemate(),
            }
        )

    @app.route("/api/demo/bot-move", methods=["POST"])
    def api_demo_bot_move() -> Response:
        data = request.get_json(silent=True) or {}
        fen = str(data.get("fen", chess.STARTING_FEN))
        try:
            board = chess.Board(fen)
        except ValueError:
            return jsonify({"error": "Μη έγκυρο FEN."}), 400
        if board.is_game_over():
            return jsonify({"game_over": True, "result": board.result()})

        choice = bot_engine.choose_move(board, user_profile=_get_session_profile())
        return jsonify(
            {
                "uci": choice["uci"],
                "san": choice["san"],
                "source": choice["source"],
                "guard_triggered": choice["guard_triggered"],
                "rejected_onnx_san": choice.get("rejected_onnx_san"),
                "clone_target": choice.get("clone_target", bot_engine.target_username),
                "onnx_confidence": choice["onnx_confidence"],
                "eval_loss_cp": choice["eval_loss_cp"],
                "bot_username": BOT_USERNAME,
            }
        )

    # --- Post-Game Recap Feed ---

    @app.route("/api/games/recap")
    def api_games_recap() -> Response:
        force_demo = request.args.get("demo") == "1"
        username = (request.args.get("username") or "").strip()
        if not username and session.get("lichess_user"):
            username = session["lichess_user"].get("username", "")

        enriched_demo = [_enrich_game_card(g) for g in DEMO_GAMES]
        if force_demo or not username:
            return jsonify({"games": enriched_demo, "source": "demo", "username": username or "vas_player"})

        try:
            max_games = min(50, max(1, int(request.args.get("max", 12))))
            params: dict[str, Any] = {
                "max": max_games,
                "pgnInJson": "true",
                "moves": "true",
                "opening": "true",
                "perfType": "ultraBullet,bullet,blitz,rapid,classical",
            }
            until_raw = (request.args.get("until") or "").strip()
            if until_raw.isdigit():
                params["until"] = int(until_raw)
            resp = requests.get(
                f"{LICHESS_API}/api/games/user/{username}",
                params=params,
                headers={
                    **_lichess_headers(),
                    "Accept": "application/x-ndjson",
                },
                timeout=20,
            )
            if resp.status_code != 200:
                return jsonify({"games": enriched_demo, "source": "demo_fallback", "username": username, "has_more": False})

            games: list[dict[str, Any]] = []
            for line in resp.text.splitlines():
                if not line.strip():
                    continue
                games.append(_enrich_game_card(_format_lichess_game(json.loads(line), username)))
            if not games and not until_raw:
                return jsonify({"games": enriched_demo, "source": "demo_empty", "username": username, "has_more": False})
            ts_list = [int(g["created_at_ms"]) for g in games if g.get("created_at_ms")]
            next_until = (min(ts_list) - 1) if ts_list else None
            return jsonify(
                {
                    "games": games,
                    "source": "lichess",
                    "username": username,
                    "has_more": len(games) >= max_games and next_until is not None,
                    "next_until": next_until,
                }
            )
        except Exception as exc:
            logger.warning("Failed to fetch recap for %s: %s", username, exc)
            return jsonify({"games": enriched_demo, "source": "demo_fallback", "username": username, "has_more": False})

    # --- 3-Tier AI Coach Analysis (with strict Fair Play enforcement) ---

    @app.route("/api/analyze-position", methods=["POST"])
    def api_analyze_position() -> Response:
        data = request.get_json(silent=True) or {}
        is_live = bool(data.get("is_live", False))
        opponent = data.get("opponent")
        rated = bool(data.get("rated", False))
        game_id = data.get("game_id")

        allowed, reason = _is_coach_allowed(is_live=is_live, opponent_username=opponent, rated=rated, game_id=game_id)
        if not allowed:
            return (
                jsonify(
                    {
                        "fair_play_locked": True,
                        "reason": reason,
                        "message": "Fair Play ενεργό: Η ανάλυση και τα σχόλια AI αποκρύπτονται σε ζωντανές παρτίδες εναντίον ανθρώπων.",
                    }
                ),
                403,
            )

        fen_before = data.get("fen_before")
        last_move_uci = data.get("last_move_uci")
        fen_current = data.get("fen") or chess.STARTING_FEN
        use_llm = bool(data.get("use_llm", True))

        try:
            board_current = chess.Board(fen_current)
        except ValueError:
            return jsonify({"error": "Μη έγκυρο FEN θέσης."}), 400

        current_eval = analyzer.analyze(board_current)
        eval_white_cp = _white_perspective_cp(current_eval, board_current.turn)
        mate_white = _white_perspective_mate(current_eval, board_current.turn)

        response: dict[str, Any] = {
            "fair_play_locked": False,
            "engine": current_eval["engine"],
            "eval_white_cp": eval_white_cp,
            "mate_white": mate_white,
            "best_move_uci": current_eval["best_move_uci"],
            "best_line_uci": current_eval["pv_uci"],
            "facts": None,
            "comment": None,
            "comment_source": "skipped",
        }

        if fen_before and last_move_uci:
            try:
                board_before = chess.Board(fen_before)
                move = chess.Move.from_uci(last_move_uci)
                if move in board_before.legal_moves:
                    before_eval = analyzer.analyze(board_before)
                    # Convert after-move eval from current side-to-move to mover's perspective
                    eval_after_mover_cp = -int(current_eval["cp"])
                    mate_after_mover = (-current_eval["mate"]) if current_eval["mate"] is not None else None
                    facts = extract_tactical_facts(
                        board_before=board_before,
                        move=move,
                        eval_before_cp=int(before_eval["cp"]),
                        eval_after_cp=eval_after_mover_cp,
                        best_move_uci=before_eval["best_move_uci"],
                        best_line_uci=before_eval["pv_uci"],
                        refutation_line_uci=current_eval["pv_uci"],
                        mate_before=before_eval["mate"],
                        mate_after=mate_after_mover,
                    )
                    odb_hit = lookup_opening_position(board_before)
                    if odb_hit:
                        facts["opening_db"] = odb_hit
                    resolved_key, is_user_key, quota = _resolve_gemini_key_and_guard()
                    allow_server = os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1"
                    quota_blocked = bool(
                        allow_server
                        and quota["guard_triggered"]
                        and not is_user_key
                        and os.getenv("GEMINI_API_KEY", "").strip()
                    )
                    coach = (
                        generate_coach_comment(facts, api_key=resolved_key)
                        if use_llm
                        else {"comment": None, "source": "skipped", "skipped": True, "usage": None, "model": ""}
                    )
                    if coach.get("usage"):
                        uid, _ = _current_user_key()
                        log_llm_usage(
                            uid,
                            coach.get("model", "gemini"),
                            coach["usage"],
                            kind="comment",
                            is_user_key=is_user_key,
                        )
                    response["facts"] = facts
                    response["comment"] = coach["comment"]
                    response["comment_source"] = coach["source"]
                    response["quota"] = quota
                    if quota_blocked:
                        response["quota_guard_triggered"] = True
                        response["quota_message"] = _quota_warning_message(quota)
            except ValueError:
                pass

        return jsonify(response)

    @app.route("/api/coach/chat", methods=["POST"])
    def api_coach_chat() -> Response:
        data = request.get_json(silent=True) or {}
        is_live = bool(data.get("is_live", False))
        allowed, reason = _is_coach_allowed(
            is_live=is_live,
            opponent_username=data.get("opponent"),
            rated=bool(data.get("rated", False)),
            game_id=data.get("game_id"),
        )
        if not allowed:
            return jsonify({"fair_play_locked": True, "reason": reason, "error": "Fair Play ενεργό."}), 403

        user_msg = str(data.get("message") or "").strip()
        if not user_msg:
            return jsonify({"error": "Γράψε μια ερώτηση για τη θέση."}), 400

        fen = str(data.get("fen") or chess.STARTING_FEN)
        lang = "en" if str(data.get("lang", "el")).lower() == "en" else "el"
        history = data.get("history") if isinstance(data.get("history"), list) else []
        client_facts = data.get("facts") if isinstance(data.get("facts"), dict) else {}

        try:
            board = chess.Board(fen)
        except ValueError:
            return jsonify({"error": "Μη έγκυρο FEN."}), 400

        sf = analyzer.analyze(board, time_limit=0.14 if analyzer.has_stockfish else 0.0)
        best_uci = sf.get("best_move_uci")
        best_san = None
        if best_uci:
            try:
                bm = chess.Move.from_uci(best_uci)
                if bm in board.legal_moves:
                    best_san = board.san(bm)
            except ValueError:
                best_san = None

        context = {
            "fen": board.fen(),
            "turn": "white" if board.turn == chess.WHITE else "black",
            "phase": detect_game_phase(board),
            "eval_white_cp": _white_perspective_cp(sf, board.turn),
            "mate_white": _white_perspective_mate(sf, board.turn),
            "best_move_san": best_san,
            "best_line_san": line_uci_to_san(board, sf.get("pv_uci") or [], max_plies=5),
            "hanging_pieces": find_hanging_pieces(board, board.turn)[:3],
            "last_move_san": data.get("last_move_san") or client_facts.get("san"),
            "last_move_classification": client_facts.get("classification"),
            "strategic_labels": ((client_facts.get("strategic") or {}).get("labels_el") or []),
            "opening_db": lookup_opening_position(board),
            "engine": sf.get("engine"),
        }

        resolved_key, is_user_key, quota = _resolve_gemini_key_and_guard()
        allow_server = os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1"
        quota_blocked = bool(
            allow_server
            and quota["guard_triggered"]
            and not is_user_key
            and os.getenv("GEMINI_API_KEY", "").strip()
        )
        res = generate_chat_reply(
            user_message=user_msg,
            context=context,
            history=history,
            lang=lang,
            api_key=resolved_key,
        )
        if res.get("usage"):
            uid, _ = _current_user_key()
            log_llm_usage(
                uid,
                res.get("model", "gemini"),
                res["usage"],
                kind="chat",
                is_user_key=is_user_key,
            )
        _track("coach_chat", f"{res['source']}:{lang}")
        payload_out: dict[str, Any] = {
            "reply": res["reply"],
            "source": res["source"],
            "usage": res.get("usage"),
            "best_move_san": best_san,
            "quota": quota,
        }
        if quota_blocked:
            payload_out["quota_guard_triggered"] = True
            payload_out["quota_message"] = _quota_warning_message(quota)
        return jsonify(payload_out)

    @app.route("/api/review-game", methods=["POST"])
    def api_review_game() -> Response:
        data = request.get_json(silent=True) or {}
        pgn_text = str(data.get("pgn", "")).strip()
        moves_san = str(data.get("moves", "")).strip()
        game_id = str(data.get("game_id", "")).strip()
        use_llm = bool(data.get("use_llm", False))
        # Review the ENTIRE game (up to 300 plies / 150 full moves!)
        max_plies = min(300, int(data.get("max_plies", 300)))

        # Helper to parse PGN robustly (handles Lichess headers/comments/empty PGN)
        def _parse_moves(raw_pgn: str, raw_san: str) -> tuple[chess.pgn.Game | None, list[chess.Move]]:
            parsed_game = chess.pgn.read_game(io.StringIO(raw_pgn.lstrip())) if raw_pgn else None
            parsed_moves = list(parsed_game.mainline_moves()) if parsed_game else []
            if raw_san:
                san_tokens = raw_san.split()
                if len(san_tokens) > len(parsed_moves):
                    b_tmp = chess.Board()
                    g_tmp = chess.pgn.Game()
                    node: chess.pgn.GameNode = g_tmp
                    san_moves: list[chess.Move] = []
                    for tok in san_tokens:
                        try:
                            mv = b_tmp.parse_san(tok)
                            san_moves.append(mv)
                            b_tmp.push(mv)
                            node = node.add_variation(mv)
                        except ValueError:
                            break
                    if len(san_moves) > len(parsed_moves):
                        return g_tmp, san_moves
            return parsed_game, parsed_moves

        game, all_moves = _parse_moves(pgn_text, moves_san)

        # If a real Lichess game still looks truncated (<= 2 plies), re-fetch authoritative PGN
        if len(all_moves) <= 2 and game_id and not game_id.startswith("demo-"):
            try:
                fetched_pgns = fetch_specific_game_pgns([game_id], access_token=session.get("lichess_token"))
                if fetched_pgns:
                    g2, m2 = _parse_moves(fetched_pgns[0], "")
                    if len(m2) > len(all_moves):
                        game, all_moves = g2, m2
            except Exception:
                pass

        if game is None or not all_moves:
            return jsonify({"error": "Αδυναμία ανάγνωσης PGN ή η παρτίδα δεν περιέχει κινήσεις."}), 400

        board = game.board()
        moves = all_moves[:max_plies]
        # Adaptive Stockfish time per position so even 100+ move endgames finish smoothly
        if not analyzer.has_stockfish:
            review_time = 0.0
        elif len(moves) > 120:
            review_time = 0.04
        elif len(moves) > 70:
            review_time = 0.06
        else:
            review_time = 0.08
        prev_eval = analyzer.analyze(board, time_limit=review_time)

        steps: list[dict[str, Any]] = [
            {
                "ply": 0,
                "fen": board.fen(),
                "san": "Έναρξη",
                "uci": None,
                "eval_white_cp": _white_perspective_cp(prev_eval, board.turn),
                "mate_white": _white_perspective_mate(prev_eval, board.turn),
                "best_move_uci": prev_eval["best_move_uci"],
                "facts": None,
                "comment": "Αρχική θέση παρτίδας. Χρησιμοποίησε τα βελάκια ← → για να δεις κάθε κίνηση με ανάλυση AI.",
                "comment_source": "intro",
            }
        ]

        # Lichess official Win%-based accuracy helpers
        def _win_percent(cp: int) -> float:
            clamped = max(-1000, min(1000, cp))
            return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * clamped)) - 1.0)

        def _move_accuracy(win_before: float, win_after: float) -> float:
            drop = max(0.0, win_before - win_after)
            val = 103.1668 * math.exp(-0.04354 * drop) - 3.1669
            return max(0.0, min(100.0, val))

        counts: dict[str, dict[str, int]] = {
            "white": {"brilliant": 0, "best": 0, "excellent": 0, "good": 0, "inaccuracy": 0, "mistake": 0, "blunder": 0},
            "black": {"brilliant": 0, "best": 0, "excellent": 0, "good": 0, "inaccuracy": 0, "mistake": 0, "blunder": 0},
        }
        loss_sums = {"white": 0.0, "black": 0.0}
        acc_lists: dict[str, list[float]] = {"white": [], "black": []}
        move_totals = {"white": 0, "black": 0}
        llm_calls_used = 0
        resolved_key, is_user_key, quota = _resolve_gemini_key_and_guard()
        allow_server = os.getenv("ALLOW_SERVER_GEMINI", "0").strip() == "1"
        quota_blocked = bool(
            allow_server
            and quota["guard_triggered"]
            and not is_user_key
            and os.getenv("GEMINI_API_KEY", "").strip()
        )

        for idx, move in enumerate(moves, start=1):
            board_before = board.copy()
            board.push(move)
            curr_eval = analyzer.analyze(board, time_limit=review_time)

            eval_after_mover_cp = -int(curr_eval["cp"])
            mate_after_mover = (-curr_eval["mate"]) if curr_eval["mate"] is not None else None
            facts = extract_tactical_facts(
                board_before=board_before,
                move=move,
                eval_before_cp=int(prev_eval["cp"]),
                eval_after_cp=eval_after_mover_cp,
                best_move_uci=prev_eval["best_move_uci"],
                best_line_uci=prev_eval["pv_uci"],
                refutation_line_uci=curr_eval["pv_uci"],
                mate_before=prev_eval["mate"],
                mate_after=mate_after_mover,
            )
            odb_hit = lookup_opening_position(board_before)
            if odb_hit:
                facts["opening_db"] = odb_hit

            color_key = facts["color"]
            cls = facts["classification"]
            if cls in counts[color_key]:
                counts[color_key][cls] += 1
            loss = max(0, -int(facts["eval_diff_cp"]))
            loss_sums[color_key] += min(loss, 800)
            move_totals[color_key] += 1

            wp_before = _win_percent(int(prev_eval["cp"]))
            wp_after = _win_percent(eval_after_mover_cp)
            mv_acc = round(_move_accuracy(wp_before, wp_after), 1)
            acc_lists[color_key].append(mv_acc)
            facts["move_accuracy"] = mv_acc

            # Limit remote Gemini calls during batch review so response stays fast
            allow_gemini = (
                use_llm
                and bool(resolved_key)
                and cls in ("blunder", "mistake", "inaccuracy")
                and llm_calls_used < 6
            )
            coach = generate_coach_comment(
                facts,
                api_key=resolved_key if allow_gemini else "",
                force=False,
            )
            if coach["source"] == "gemini":
                llm_calls_used += 1
                if coach.get("usage"):
                    uid, _ = _current_user_key()
                    log_llm_usage(
                        uid,
                        coach.get("model", "gemini"),
                        coach["usage"],
                        kind="review",
                        is_user_key=is_user_key,
                    )

            steps.append(
                {
                    "ply": idx,
                    "fen": board.fen(),
                    "san": facts["san"],
                    "uci": facts["uci"],
                    "eval_white_cp": _white_perspective_cp(curr_eval, board.turn),
                    "mate_white": _white_perspective_mate(curr_eval, board.turn),
                    "best_move_uci": prev_eval["best_move_uci"],
                    "facts": facts,
                    "comment": coach["comment"],
                    "comment_source": coach["source"],
                }
            )
            prev_eval = curr_eval

        def _accuracy(color_key: str) -> float:
            vals = acc_lists[color_key]
            if not vals:
                return 100.0
            # Blend arithmetic mean & harmonic mean (Lichess-style penalization of blunders)
            arith = sum(vals) / len(vals)
            safe_vals = [max(1.0, v) for v in vals]
            harm = len(safe_vals) / sum(1.0 / v for v in safe_vals)
            return round(max(0.0, min(100.0, (arith + harm) / 2.0)), 1)

        _track("review_game", f"plies:{len(moves)}")
        return jsonify(
            {
                "headers": dict(game.headers),
                "engine": prev_eval["engine"],
                "steps": steps,
                "quota": quota,
                "quota_guard_triggered": quota_blocked,
                "quota_message": _quota_warning_message(quota) if quota_blocked else None,
                "summary": {
                    "white_accuracy": _accuracy("white"),
                    "black_accuracy": _accuracy("black"),
                    "white_acpl": round(loss_sums["white"] / max(1, move_totals["white"]), 1),
                    "black_acpl": round(loss_sums["black"] / max(1, move_totals["black"]), 1),
                    "counts": counts,
                },
            }
        )

    @app.teardown_appcontext
    def _noop(_exc: Any) -> None:
        return None

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    try:
        app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG") == "1", threaded=True)
    finally:
        app.extensions["cleanup"]()
