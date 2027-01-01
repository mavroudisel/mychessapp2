"""Deterministic tactical facts extractor using python-chess.

Serves as Tier 2 of the 3-Tier AI Coach Engine:
    Stockfish -> python-chess Tactical Facts -> Gemini Flash (Greek narrator)

Every fact returned here is mathematically verified against the legal chess
position so the LLM cannot hallucinate non-existent captures, checks, or forks.
"""

from __future__ import annotations

from typing import Any

import chess

PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

PIECE_NAMES_EL: dict[chess.PieceType, str] = {
    chess.PAWN: "πιόνι",
    chess.KNIGHT: "ίππος",
    chess.BISHOP: "αξιωματικός",
    chess.ROOK: "πύργος",
    chess.QUEEN: "βασίλισσα",
    chess.KING: "βασιλιάς",
}

PIECE_NAMES_GEN_EL: dict[chess.PieceType, str] = {
    chess.PAWN: "πιονιού",
    chess.KNIGHT: "ίππου",
    chess.BISHOP: "αξιωματικού",
    chess.ROOK: "πύργου",
    chess.QUEEN: "βασίλισσας",
    chess.KING: "βασιλιά",
}

CLASSIFICATION_META: dict[str, dict[str, str]] = {
    "brilliant": {
        "label_el": "Λαμπρή",
        "label_en": "Brilliant",
        "symbol": "!!",
        "desc_el": "Θυσία ή εξαιρετικό τακτικό εύρημα που διατηρεί/κερδίζει μεγάλο πλεονέκτημα",
    },
    "best": {
        "label_el": "Καλύτερη",
        "label_en": "Best",
        "symbol": "★",
        "desc_el": "Η κορυφαία επιλογή του Stockfish (≤ 10 cp απώλεια)",
    },
    "excellent": {
        "label_el": "Εξαιρετική",
        "label_en": "Great",
        "symbol": "!",
        "desc_el": "Πολύ δυνατή κίνηση κοντά στην κορυφαία (11–30 cp)",
    },
    "good": {
        "label_el": "Καλή",
        "label_en": "Good",
        "symbol": "✓",
        "desc_el": "Σταθερή κίνηση χωρίς σημαντικό λάθος (31–60 cp)",
    },
    "inaccuracy": {
        "label_el": "Ανακρίβεια",
        "label_en": "Inaccuracy",
        "symbol": "?!",
        "desc_el": "Επιτρέπει μικρή βελτίωση στον αντίπαλο (61–110 cp)",
    },
    "mistake": {
        "label_el": "Λάθος",
        "label_en": "Mistake",
        "symbol": "?",
        "desc_el": "Αισθητή απώλεια αξιολόγησης ή ευκαιρίας (111–220 cp)",
    },
    "blunder": {
        "label_el": "Χοντρό λάθος",
        "label_en": "Blunder",
        "symbol": "??",
        "desc_el": "Σοβαρό λάθος (> 220 cp απώλεια ή χάνει/επιτρέπει ματ)",
    },
}


def material_balance(board: chess.Board, perspective: chess.Color) -> int:
    """Compute material balance in pawn units from `perspective`."""
    score = 0
    for piece_type, value in PIECE_VALUES.items():
        if value == 0:
            continue
        score += len(board.pieces(piece_type, perspective)) * value
        score -= len(board.pieces(piece_type, not perspective)) * value
    return score


def find_hanging_pieces(board: chess.Board, color: chess.Color) -> list[dict[str, Any]]:
    """Find pieces belonging to `color` that are attacked and undefended or attacked by a cheaper piece."""
    opponent = not color
    hanging: list[dict[str, Any]] = []

    for square, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue

        attackers = board.attackers(opponent, square)
        if not attackers:
            continue

        defenders = board.attackers(color, square)
        min_attacker_val = min(
            PIECE_VALUES.get(board.piece_at(sq).piece_type, 99)  # type: ignore[union-attr]
            for sq in attackers
        )
        piece_val = PIECE_VALUES[piece.piece_type]

        is_undefended = len(defenders) == 0
        attacked_by_cheaper = min_attacker_val < piece_val

        if is_undefended or attacked_by_cheaper:
            hanging.append(
                {
                    "square": chess.square_name(square),
                    "piece": piece.symbol(),
                    "piece_name_el": PIECE_NAMES_EL[piece.piece_type],
                    "value": piece_val,
                    "undefended": is_undefended,
                    "attacked_by_cheaper": attacked_by_cheaper,
                    "attackers": len(attackers),
                    "defenders": len(defenders),
                }
            )

    hanging.sort(key=lambda item: (item["value"], item["undefended"]), reverse=True)
    return hanging


def detect_castling_right_loss(
    board_before: chess.Board,
    board_after: chess.Board,
    mover: chess.Color,
    move: chess.Move,
) -> list[str]:
    """Return castling sides ('kingside', 'queenside') lost without actually castling."""
    if board_before.is_castling(move):
        return []

    lost: list[str] = []
    if board_before.has_kingside_castling_rights(mover) and not board_after.has_kingside_castling_rights(mover):
        lost.append("kingside")
    if board_before.has_queenside_castling_rights(mover) and not board_after.has_queenside_castling_rights(mover):
        lost.append("queenside")
    return lost


def line_uci_to_san(board: chess.Board, line_uci: list[str], max_plies: int = 6) -> list[str]:
    """Convert a UCI principal variation into readable SAN moves safely."""
    temp = board.copy()
    san_moves: list[str] = []
    for uci in line_uci[:max_plies]:
        try:
            move = chess.Move.from_uci(uci)
            if move not in temp.legal_moves:
                break
            san_moves.append(temp.san(move))
            temp.push(move)
        except ValueError:
            break
    return san_moves


def pv_material_swing(board_after: chess.Board, refutation_uci: list[str], mover: chess.Color, max_plies: int = 6) -> int:
    """Measure the material change (in pawn units) for `mover` along the opponent's refutation PV."""
    start_bal = material_balance(board_after, mover)
    temp = board_after.copy()
    for uci in refutation_uci[:max_plies]:
        try:
            move = chess.Move.from_uci(uci)
            if move not in temp.legal_moves:
                break
            temp.push(move)
        except ValueError:
            break
    end_bal = material_balance(temp, mover)
    return end_bal - start_bal


def classify_move(
    eval_diff_cp: int,
    played_uci: str,
    best_move_uci: str | None,
    mate_before: int | None,
    mate_after: int | None,
    is_checkmate: bool = False,
) -> str:
    """Classify a move from the mover's perspective (negative eval_diff_cp = loss)."""
    if is_checkmate:
        return "best"

    # Missed forced mate for mover or allowed forced mate for opponent
    if mate_after is not None and mate_after < 0:
        return "blunder"
    if mate_before is not None and mate_before > 0 and (mate_after is None or mate_after < 0):
        return "blunder"

    if best_move_uci and played_uci == best_move_uci:
        return "best"

    loss = -eval_diff_cp
    if loss <= 10:
        return "best"
    if loss <= 30:
        return "excellent"
    if loss <= 60:
        return "good"
    if loss <= 110:
        return "inaccuracy"
    if loss <= 220:
        return "mistake"
    return "blunder"


def detect_fork_or_double_attack(board_after: chess.Board, move: chess.Move, mover: chess.Color) -> list[str]:
    """Detect if the moved piece now attacks 2+ valuable undefended/higher-value opponent pieces."""
    to_sq = move.to_square
    moved_piece = board_after.piece_at(to_sq)
    if not moved_piece or moved_piece.piece_type == chess.KING:
        return []

    opponent = not mover
    moved_val = PIECE_VALUES[moved_piece.piece_type]
    targets: list[str] = []

    for sq in board_after.attacks(to_sq):
        target = board_after.piece_at(sq)
        if not target or target.color != opponent or target.piece_type == chess.PAWN:
            continue
        target_val = PIECE_VALUES[target.piece_type]
        if target.piece_type == chess.KING or target_val > moved_val or not board_after.attackers(opponent, sq):
            targets.append(f"{PIECE_NAMES_EL[target.piece_type]} στο {chess.square_name(sq)}")

    return targets if len(targets) >= 2 else []


def extract_tactical_facts(
    board_before: chess.Board,
    move: chess.Move,
    eval_before_cp: int,
    eval_after_cp: int,
    best_move_uci: str | None = None,
    best_line_uci: list[str] | None = None,
    refutation_line_uci: list[str] | None = None,
    mate_before: int | None = None,
    mate_after: int | None = None,
) -> dict[str, Any]:
    """Build a strictly factual JSON-serializable tactical summary for a move.

    Note: `eval_before_cp`, `eval_after_cp`, `mate_before`, and `mate_after` are
    expected from the **mover's** perspective (positive = good for the player
    who just moved).
    """
    mover = board_before.turn
    move_uci = move.uci()
    move_san = board_before.san(move)

    captured = board_before.piece_at(move.to_square)
    if board_before.is_en_passant(move):
        captured_type: chess.PieceType | None = chess.PAWN
    else:
        captured_type = captured.piece_type if captured else None

    is_castle = board_before.is_castling(move)
    is_promotion = move.promotion is not None

    board_after = board_before.copy()
    board_after.push(move)

    gives_check = board_after.is_check()
    is_checkmate = board_after.is_checkmate()
    is_stalemate = board_after.is_stalemate()

    lost_castling = detect_castling_right_loss(board_before, board_after, mover, move)
    hanging_after = find_hanging_pieces(board_after, mover)
    opp_hanging_after = find_hanging_pieces(board_after, not mover)
    double_attack_targets = detect_fork_or_double_attack(board_after, move, mover)

    eval_diff_cp = eval_after_cp - eval_before_cp
    best_line = best_line_uci or ([best_move_uci] if best_move_uci else [])
    refutation_line = refutation_line_uci or []

    best_move_san: str | None = None
    if best_move_uci:
        try:
            bm = chess.Move.from_uci(best_move_uci)
            if bm in board_before.legal_moves:
                best_move_san = board_before.san(bm)
        except ValueError:
            best_move_san = None

    best_line_san = line_uci_to_san(board_before, best_line, max_plies=5)
    refutation_line_san = line_uci_to_san(board_after, refutation_line, max_plies=5)
    refutation_swing = pv_material_swing(board_after, refutation_line, mover, max_plies=6)

    classification = classify_move(
        eval_diff_cp=eval_diff_cp,
        played_uci=move_uci,
        best_move_uci=best_move_uci,
        mate_before=mate_before,
        mate_after=mate_after,
        is_checkmate=is_checkmate,
    )
    meta = CLASSIFICATION_META[classification]

    return {
        "move_number": board_before.fullmove_number,
        "color": "white" if mover == chess.WHITE else "black",
        "color_el": "Λευκά" if mover == chess.WHITE else "Μαύρα",
        "uci": move_uci,
        "san": move_san,
        "eval_before_cp": int(eval_before_cp),
        "eval_after_cp": int(eval_after_cp),
        "eval_diff_cp": int(eval_diff_cp),
        "mate_before": mate_before,
        "mate_after": mate_after,
        "classification": classification,
        "classification_label_el": meta["label_el"],
        "classification_label_en": meta["label_en"],
        "classification_symbol": meta["symbol"],
        "classification_desc_el": meta["desc_el"],
        "best_move_uci": best_move_uci,
        "best_move_san": best_move_san,
        "best_line_uci": best_line[:5],
        "best_line_san": best_line_san,
        "refutation_line_uci": refutation_line[:5],
        "refutation_line_san": refutation_line_san,
        "refutation_material_swing": refutation_swing,
        "captured_piece": chess.piece_symbol(captured_type) if captured_type else None,
        "captured_piece_el": PIECE_NAMES_EL[captured_type] if captured_type else None,
        "gives_check": gives_check,
        "is_checkmate": is_checkmate,
        "is_stalemate": is_stalemate,
        "is_castle": is_castle,
        "is_promotion": is_promotion,
        "lost_castling_right": lost_castling,
        "hanging_pieces_after": hanging_after[:3],
        "opponent_hanging_after": opp_hanging_after[:2],
        "double_attack_targets": double_attack_targets,
        "material_balance_after": material_balance(board_after, mover),
    }
