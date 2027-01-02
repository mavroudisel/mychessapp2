"""Unit & integration tests for core modules (no external API keys or torch required)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chess
import numpy as np

from bot_worker import PersonalizedBotEngine, board_to_tensor
from coach_llm import generate_coach_comment, should_narrate
from hybrid_coach_app import create_app
from lichess_auth import build_authorization_url, generate_pkce_pair, generate_state
from player_style import build_profile_from_pgns
from tactical_detector import extract_tactical_facts


class TestBoardEncoding(unittest.TestCase):
    def test_tensor_shape_and_piece_channels(self) -> None:
        board = chess.Board()
        t = board_to_tensor(board)
        self.assertEqual(t.shape, (1, 12, 8, 8))
        self.assertEqual(t.dtype, np.float32)
        # 32 pieces on the starting board
        self.assertAlmostEqual(float(t.sum()), 32.0)
        # White King on e1 -> channel 5, row 7, col 4
        self.assertEqual(t[0, 5, 7, 4], 1.0)
        # Black King on e8 -> channel 11, row 0, col 4
        self.assertEqual(t[0, 11, 0, 4], 1.0)


class TestPKCEAuth(unittest.TestCase):
    def test_pkce_pair_and_url(self) -> None:
        verifier, challenge = generate_pkce_pair()
        state = generate_state()
        self.assertGreater(len(verifier), 40)
        self.assertNotEqual(verifier, challenge)
        self.assertNotIn("=", challenge)
        url = build_authorization_url("test-client", "http://localhost:5000/auth/callback", challenge, state)
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("board%3Aplay", url)
        self.assertIn("challenge%3Awrite", url)


class TestTacticalDetectorAndCoach(unittest.TestCase):
    def test_detects_hanging_queen_blunder(self) -> None:
        # Scholar-like blunder where White hangs the queen on h5? Or simple Nxf7 / Qxh7 blunder.
        board = chess.Board("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
        # White hangs queen with 2. Qg4?
        move = chess.Move.from_uci("d1g4")
        facts = extract_tactical_facts(
            board_before=board,
            move=move,
            eval_before_cp=20,
            eval_after_cp=-900,
            best_move_uci="e4d5",
            best_line_uci=["e4d5", "d8d5"],
            refutation_line_uci=["c8g4"],
        )
        self.assertEqual(facts["classification"], "blunder")
        self.assertTrue(any(h["piece"] == "Q" for h in facts["hanging_pieces_after"]))
        self.assertTrue(should_narrate(facts))

        # Rule-based Greek fallback when GEMINI_API_KEY is empty
        res = generate_coach_comment(facts, api_key="")
        self.assertEqual(res["source"], "rule_based")
        self.assertIsNotNone(res["comment"])
        self.assertIn("Qg4", res["comment"])

    def test_skips_quiet_move(self) -> None:
        board = chess.Board()
        move = chess.Move.from_uci("a2a3")
        facts = extract_tactical_facts(
            board_before=board,
            move=move,
            eval_before_cp=20,
            eval_after_cp=22,
            best_move_uci="a2a3",
        )
        self.assertFalse(should_narrate(facts))
        res = generate_coach_comment(facts, api_key="")
        self.assertTrue(res["skipped"])
        self.assertIsNone(res["comment"])

    def test_explains_strategic_themes_in_greek(self) -> None:
        board = chess.Board("3r2k1/pp3ppp/8/8/8/8/PP3PPP/R5K1 w - - 0 20")
        move = chess.Move.from_uci("a1e1")
        facts = extract_tactical_facts(
            board_before=board,
            move=move,
            eval_before_cp=10,
            eval_after_cp=20,
            best_move_uci="a1e1",
        )
        self.assertIn("Ανοιχτή στήλη", facts["strategic"]["labels_el"])
        res = generate_coach_comment(facts, api_key="")
        self.assertFalse(res["skipped"])
        self.assertIn("ανοιχτή στήλη", res["comment"])

    def test_detects_castling_loss(self) -> None:
        board = chess.Board("rnbqk2r/pppp1ppp/5n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
        move = chess.Move.from_uci("e1e2")
        facts = extract_tactical_facts(
            board_before=board,
            move=move,
            eval_before_cp=30,
            eval_after_cp=-180,
            best_move_uci="e1g1",
        )
        self.assertIn("kingside", facts["lost_castling_right"])
        self.assertIn("queenside", facts["lost_castling_right"])


class TestBotEngineFallback(unittest.TestCase):
    def test_choose_move_without_onnx_or_stockfish(self) -> None:
        engine = PersonalizedBotEngine(model_path="nonexistent.onnx", vocab_path="nonexistent.npz")
        try:
            board = chess.Board()
            choice = engine.choose_move(board)
            self.assertIn(choice["move"], board.legal_moves)
            self.assertEqual(choice["uci"], choice["move"].uci())
        finally:
            engine.close()


class TestFlaskAppAndFairPlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("BOT_USERNAME", "vas_ai_bot1")
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        if "cleanup" in cls.app.extensions:
            cls.app.extensions["cleanup"]()

    def test_index_and_health(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"ChessCoach AI", r.data)

        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        data = h.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["bot_username"], "vas_ai_bot1")

    def test_fair_play_blocks_live_human_game(self) -> None:
        r = self.client.post(
            "/api/analyze-position",
            json={
                "fen": chess.STARTING_FEN,
                "is_live": True,
                "opponent": "some_human_player",
                "rated": False,
            },
        )
        self.assertEqual(r.status_code, 403)
        self.assertTrue(r.get_json()["fair_play_locked"])

    def test_fair_play_allows_casual_bot_game(self) -> None:
        r = self.client.post(
            "/api/analyze-position",
            json={
                "fen": chess.STARTING_FEN,
                "is_live": True,
                "opponent": "vas_ai_bot1",
                "rated": False,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()["fair_play_locked"])

    def test_fair_play_blocks_rated_even_against_bot(self) -> None:
        r = self.client.post(
            "/api/analyze-position",
            json={
                "fen": chess.STARTING_FEN,
                "is_live": True,
                "opponent": "vas_ai_bot1",
                "rated": True,
            },
        )
        self.assertEqual(r.status_code, 403)

    def test_recap_demo_and_review_game(self) -> None:
        recap = self.client.get("/api/games/recap?demo=1")
        self.assertEqual(recap.status_code, 200)
        games = recap.get_json()["games"]
        self.assertGreaterEqual(len(games), 3)
        self.assertIn("final_fen", games[0])
        self.assertGreater(games[0]["move_count"], 0)

        review = self.client.post(
            "/api/review-game",
            json={"pgn": games[0]["pgn"], "use_llm": False, "max_plies": 10},
        )
        self.assertEqual(review.status_code, 200)
        body = review.get_json()
        self.assertEqual(len(body["steps"]), 11)
        self.assertIn("white_accuracy", body["summary"])
        self.assertIn("counts", body["summary"])


class TestPlayerStyleProfile(unittest.TestCase):
    def test_build_profile_and_bot_uses_user_move(self) -> None:
        pgn = (
            '[White "alice"]\n[Black "bob"]\n[Opening "French Defense"]\n\n'
            '1. e4 e6 2. d4 d5 3. Nc3 Nf6 1-0'
        )
        profile = build_profile_from_pgns([pgn, pgn], username="alice")
        self.assertEqual(profile["games_analyzed"], 2)
        self.assertGreater(profile["positions_indexed"], 0)
        self.assertEqual(profile["top_openings"][0]["name"], "French Defense")

        engine = PersonalizedBotEngine(model_path="nonexistent.onnx", vocab_path="nonexistent.npz")
        try:
            engine.set_user_profile(profile)
            board = chess.Board()
            choice = engine.choose_move(board)
            self.assertEqual(choice["uci"], "e2e4")
            self.assertEqual(choice["source"], "user_profile")
        finally:
            engine.close()

    def test_train_profile_from_specific_pgn_endpoint(self) -> None:
        from hybrid_coach_app import create_app

        app = create_app()
        app.config["TESTING"] = True
        try:
            client = app.test_client()
            custom_pgn = (
                '[White "custom_user"]\n[Black "opp"]\n[Opening "Caro-Kann Defense"]\n\n'
                '1. e4 c6 2. d4 d5 3. Nc3 dxe4 1-0'
            )
            r = client.post(
                "/api/bot/train-profile",
                json={"username": "custom_user", "pgns": [custom_pgn], "merge": False},
            )
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertEqual(body["mode"], "specific_games")
            self.assertEqual(body["profile"]["games_analyzed"], 1)
            # Bot immediately knows 1... c6 (from custom_pgn)
            # Verify via demo/bot-move after 1. e4
            r_play = client.post(
                "/api/demo/bot-move",
                json={"fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"},
            )
            # Note: custom_user played White in custom_pgn so 1. e4 is in book
            self.assertEqual(r_play.status_code, 200)
            r_white = client.post(
                "/api/demo/bot-move",
                json={"fen": chess.STARTING_FEN},
            )
            self.assertEqual(r_white.get_json()["uci"], "e2e4")
            self.assertEqual(r_white.get_json()["source"], "user_profile")
        finally:
            # Clean up temporary test profile file & engines
            p = Path("user_profiles/custom_user.json")
            if p.exists():
                p.unlink()
            app.extensions["cleanup"]()

    def test_win_percent_accuracy_penalizes_blunders_realistically(self) -> None:
        from hybrid_coach_app import create_app

        app = create_app()
        app.config["TESTING"] = True
        try:
            client = app.test_client()
            # White hangs queen immediately on move 2 (2. Qg4? Bxg4)
            blunder_pgn = "1. e4 d5 2. Qg4 Bxg4 3. h3 Bh5 4. g4 Bg6 0-1"
            r = client.post("/api/review-game", json={"pgn": blunder_pgn, "use_llm": False})
            self.assertEqual(r.status_code, 200)
            summary = r.get_json()["summary"]
            # White hung the queen -> accuracy MUST be dramatically lower than Black's
            self.assertLess(summary["white_accuracy"], 70.0)
            self.assertGreater(summary["black_accuracy"], summary["white_accuracy"])
        finally:
            app.extensions["cleanup"]()

    def test_llm_quota_guard_and_user_key_endpoints(self) -> None:
        import os
        import tempfile
        from usage_stats import get_llm_quota_status, log_llm_usage
        from hybrid_coach_app import create_app

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "stats.db"
            prev_tok = os.environ.get("GEMINI_FREE_DAILY_TOKEN_LIMIT")
            prev_req = os.environ.get("GEMINI_FREE_DAILY_REQUEST_LIMIT")
            os.environ["GEMINI_FREE_DAILY_TOKEN_LIMIT"] = "900"
            os.environ["GEMINI_FREE_DAILY_REQUEST_LIMIT"] = "30"
            try:
                log_llm_usage("u1", "gemini-2.5-flash", {"total_tokens": 200}, is_user_key=False, db_path=db)
                q1 = get_llm_quota_status(db_path=db)
                self.assertFalse(q1["guard_triggered"])
                self.assertEqual(q1["token_guard_limit"], 300)  # 1/3 of 900

                # User BYO key usage must NOT count toward server 1/3 guard
                log_llm_usage("u1", "gemini-2.5-flash", {"total_tokens": 500}, is_user_key=True, db_path=db)
                q2 = get_llm_quota_status(db_path=db)
                self.assertFalse(q2["guard_triggered"])

                # Crossing 1/3 with server key triggers guard
                log_llm_usage("u2", "gemini-2.5-flash", {"total_tokens": 150}, is_user_key=False, db_path=db)
                q3 = get_llm_quota_status(db_path=db)
                self.assertTrue(q3["guard_triggered"])
                self.assertEqual(q3["reason"], "tokens")
            finally:
                if prev_tok is None:
                    os.environ.pop("GEMINI_FREE_DAILY_TOKEN_LIMIT", None)
                else:
                    os.environ["GEMINI_FREE_DAILY_TOKEN_LIMIT"] = prev_tok
                if prev_req is None:
                    os.environ.pop("GEMINI_FREE_DAILY_REQUEST_LIMIT", None)
                else:
                    os.environ["GEMINI_FREE_DAILY_REQUEST_LIMIT"] = prev_req

        app = create_app()
        app.config["TESTING"] = True
        try:
            client = app.test_client()
            r0 = client.get("/api/llm/quota")
            self.assertEqual(r0.status_code, 200)
            self.assertFalse(r0.get_json()["has_user_key"])

            r_bad = client.post("/api/llm/user-key", json={"api_key": "short"})
            self.assertEqual(r_bad.status_code, 400)

            r_set = client.post("/api/llm/user-key", json={"api_key": "AIzaSyTestFakeKeyValueForUnitTestOnly12345"})
            self.assertEqual(r_set.status_code, 200)
            self.assertTrue(r_set.get_json()["has_user_key"])

            r_chk = client.get("/api/llm/quota")
            self.assertTrue(r_chk.get_json()["has_user_key"])
            self.assertEqual(r_chk.get_json()["active_mode"], "user_key")

            r_del = client.delete("/api/llm/user-key")
            self.assertEqual(r_del.status_code, 200)
            self.assertFalse(r_del.get_json()["has_user_key"])
        finally:
            app.extensions["cleanup"]()

    def test_puzzles_from_trained_games_endpoints(self) -> None:
        from hybrid_coach_app import create_app

        app = create_app()
        app.config["TESTING"] = True
        try:
            client = app.test_client()
            # Train a profile containing a real legal tactical blunder (White hangs Q on move 4)
            blunder_pgn = (
                '[White "pz_user"]\n[Black "opp"]\n[Opening "Italian Game"]\n'
                '[Site "https://lichess.org/AbCdEf99"]\n\n'
                '1. e4 e5 2. Bc4 Nc6 3. Qh5 g6 4. Qxe5+ Nxe5 0-1'
            )
            r_tr = client.post(
                "/api/bot/train-profile",
                json={"username": "pz_user", "pgns": [blunder_pgn], "merge": False},
            )
            self.assertEqual(r_tr.status_code, 200)

            r_gen = client.post("/api/puzzles/generate", json={"max_puzzles": 5})
            self.assertEqual(r_gen.status_code, 200)
            body = r_gen.get_json()
            self.assertTrue(body["ok"])
            self.assertEqual(body["source"], "trained_games")
            self.assertGreaterEqual(len(body["puzzles"]), 1)
            pz = body["puzzles"][0]
            self.assertIn("fen", pz)
            self.assertIn("solution_uci", pz)
            self.assertIn("played_san", pz)
            self.assertIn("hint_square", pz)
            self.assertNotEqual(pz["solution_uci"], pz["played_uci"])

            r_get = client.get("/api/puzzles")
            self.assertEqual(r_get.status_code, 200)
            self.assertGreaterEqual(len(r_get.get_json()["puzzles"]), 1)
        finally:
            p = Path("user_profiles/pz_user.json")
            if p.exists():
                p.unlink()
            app.extensions["cleanup"]()


def tearDownModule() -> None:
    import hybrid_coach_app

    if "cleanup" in hybrid_coach_app.app.extensions:
        hybrid_coach_app.app.extensions["cleanup"]()


if __name__ == "__main__":
    unittest.main()
