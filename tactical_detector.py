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

PIECE_NAMES_ACC_EL: dict[chess.PieceType, str] = {
    chess.PAWN: "το πιόνι",
    chess.KNIGHT: "τον ίππο",
    chess.BISHOP: "τον αξιωματικό",
    chess.ROOK: "τον πύργο",
    chess.QUEEN: "τη βασίλισσα",
    chess.KING: "τον βασιλιά",
}

PIECE_NAMES_GEN_ACC_EL: dict[chess.PieceType, str] = {
    chess.PAWN: "του πιονιού",
    chess.KNIGHT: "του ίππου",
    chess.BISHOP: "του αξιωματικού",
    chess.ROOK: "του πύργου",
    chess.QUEEN: "της βασίλισσας",
    chess.KING: "του βασιλιά",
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


CENTER_SQUARES = {chess.E4, chess.D4, chess.E5, chess.D5}
EXTENDED_CENTER = {
    chess.C3, chess.D3, chess.E3, chess.F3,
    chess.C4, chess.F4, chess.C5, chess.F5,
    chess.C6, chess.D6, chess.E6, chess.F6,
}
START_MINORS = {
    chess.WHITE: {chess.B1, chess.G1, chess.C1, chess.F1},
    chess.BLACK: {chess.B8, chess.G8, chess.C8, chess.F8},
}


def detect_game_phase(board: chess.Board) -> str:
    """Classify the current position as opening, middlegame, or endgame."""
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(board.pieces(chess.QUEEN, chess.BLACK))
    non_pawn_mat = 0
    for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        non_pawn_mat += (len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))) * PIECE_VALUES[pt]
    if board.fullmove_number <= 10 and non_pawn_mat >= 46:
        return "opening"
    if queens == 0 or non_pawn_mat <= 22:
        return "endgame"
    return "middlegame"


def _is_passed_pawn(board: chess.Board, sq: chess.Square, color: chess.Color) -> bool:
    file_idx = chess.square_file(sq)
    rank_idx = chess.square_rank(sq)
    enemy_pawns = board.pieces(chess.PAWN, not color)
    for ep in enemy_pawns:
        if abs(chess.square_file(ep) - file_idx) <= 1:
            ep_rank = chess.square_rank(ep)
            if (color == chess.WHITE and ep_rank > rank_idx) or (color == chess.BLACK and ep_rank < rank_idx):
                return False
    return True


def _are_rooks_connected(board: chess.Board, color: chess.Color) -> bool:
    rooks = list(board.pieces(chess.ROOK, color))
    if len(rooks) < 2:
        return False
    r1, r2 = rooks[0], rooks[1]
    return r2 in board.attacks(r1)


def _creates_pin_on_valuable(board_after: chess.Board, move: chess.Move, mover: chess.Color) -> list[str]:
    """Detect if the moved sliding piece now pins an enemy piece against King/Queen."""
    piece = board_after.piece_at(move.to_square)
    if not piece or piece.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        return []
    opponent = not mover
    pins: list[str] = []
    # Check pinned pieces to opponent king
    for sq, p in board_after.piece_map().items():
        if p.color != opponent or p.piece_type == chess.KING:
            continue
        if board_after.is_pinned(opponent, sq):
            pin_mask = board_after.pin(opponent, sq)
            if pin_mask & chess.BB_SQUARES[move.to_square]:
                pins.append(f"{PIECE_NAMES_EL[p.piece_type]} στο {chess.square_name(sq)}")
    return pins[:2]


def extract_strategic_themes(
    board_before: chess.Board,
    board_after: chess.Board,
    move: chess.Move,
    mover: chess.Color,
    captured_type: chess.PieceType | None,
) -> dict[str, Any]:
    """Extract deterministic chess strategy themes explaining the PLAN behind a move."""
    piece = board_before.piece_at(move.from_square)
    if not piece:
        return {"phase": detect_game_phase(board_after), "labels_el": [], "notes_el": []}

    phase = detect_game_phase(board_after)
    opponent = not mover
    labels: list[str] = []
    notes: list[str] = []

    to_sq = move.to_square
    to_rank = chess.square_rank(to_sq)
    to_file = chess.square_file(to_sq)
    to_name = chess.square_name(to_sq)
    rel_rank = (to_rank + 1) if mover == chess.WHITE else (8 - to_rank)

    # 1. Castling & King safety
    if board_before.is_castling(move):
        side_el = "μικρό ροκέ" if chess.square_file(to_sq) > chess.square_file(move.from_square) else "μεγάλο ροκέ"
        labels.append("Ασφάλεια βασιλιά")
        notes.append(f"Με το {side_el} ασφαλίζεις τον βασιλιά και φέρνεις τον πύργο στο παιχνίδι.")

    # 2. Minor piece development & center control
    if piece.piece_type in (chess.KNIGHT, chess.BISHOP) and move.from_square in START_MINORS[mover]:
        labels.append("Ανάπτυξη")
        if to_sq in CENTER_SQUARES or to_sq in EXTENDED_CENTER:
            notes.append(f"Αναπτύσσεις {PIECE_NAMES_ACC_EL[piece.piece_type]} σε ενεργό τετράγωνο ({to_name}) με επιρροή στο κέντρο.")
        else:
            notes.append(f"Ολοκληρώνεις την ανάπτυξη {PIECE_NAMES_GEN_ACC_EL[piece.piece_type]} στο {to_name}.")

    # 3. Center occupation & pawn breaks
    if piece.piece_type == chess.PAWN:
        if to_sq in CENTER_SQUARES:
            labels.append("Έλεγχος κέντρου")
            notes.append(f"Καταλαμβάνεις ζωτικό χώρο στο κέντρο με το πιόνι στο {to_name}.")
        elif to_sq in EXTENDED_CENTER and rel_rank >= 4:
            # Check if pawn attacks an enemy pawn (pawn break!)
            enemy_pawn_attacked = any(
                (board_after.piece_at(sq) and board_after.piece_at(sq).color == opponent and board_after.piece_at(sq).piece_type == chess.PAWN)
                for sq in board_after.attacks(to_sq)
            )
            if enemy_pawn_attacked:
                labels.append("Ρήγμα πιονιών")
                notes.append(f"Επιχειρείς ρήγμα πιονιών στο {to_name} για να ανοίξεις γραμμές και να αμφισβητήσεις τη δομή του αντιπάλου.")
            elif rel_rank == 5:
                labels.append("Κέρδος χώρου")
                notes.append(f"Κερδίζεις χώρο στην πτέρυγα/κέντρο περιορίζοντας την κινητικότητα των αντίπαλων κομματιών.")

        # Fianchetto setup
        if phase == "opening" and to_name in ("g3", "b3", "g6", "b6"):
            labels.append("Fianchetto")
            notes.append(f"Προετοιμάζεις fianchetto του αξιωματικού στη μακριά διαγώνιο.")

        # Passed pawn creation / push
        if _is_passed_pawn(board_after, to_sq, mover) and rel_rank >= 5:
            labels.append("Ελεύθερο πιόνι")
            notes.append(f"Το πιόνι στο {to_name} είναι ελεύθερο και αποτελεί σοβαρή απειλή προαγωγής (ειδικά στο φινάλε).")

    # 4. Rook activation (open/semi-open file, 7th rank, connected rooks)
    if piece.piece_type == chess.ROOK:
        own_pawns_on_file = sum(1 for sq in board_after.pieces(chess.PAWN, mover) if chess.square_file(sq) == to_file)
        opp_pawns_on_file = sum(1 for sq in board_after.pieces(chess.PAWN, opponent) if chess.square_file(sq) == to_file)
        file_letter = chess.FILE_NAMES[to_file]
        if own_pawns_on_file == 0 and opp_pawns_on_file == 0:
            labels.append("Ανοιχτή στήλη")
            notes.append(f"Ο πύργος καταλαμβάνει την ανοιχτή στήλη {file_letter}, αυξάνοντας την πίεση σε βάθος.")
        elif own_pawns_on_file == 0:
            labels.append("Ημιανοιχτή στήλη")
            notes.append(f"Ο πύργος στοχεύει την ημιανοιχτή στήλη {file_letter}, πιέζοντας τα αντίπαλα πιόνια.")
        if rel_rank == 7:
            labels.append("7η γραμμή")
            notes.append("Η εισβολή πύργου στην 7η γραμμή παραλύει τα αντίπαλα πιόνια και απειλεί τον βασιλιά.")
        elif _are_rooks_connected(board_after, mover) and not _are_rooks_connected(board_before, mover):
            labels.append("Συνδεδεμένοι πύργοι")
            notes.append("Συνδέεις τους πύργους σου ώστε να αλληλοϋποστηρίζονται και να κυριαρχούν στις γραμμές.")

    # 5. Knight outpost
    if piece.piece_type == chess.KNIGHT and to_sq in (EXTENDED_CENTER | CENTER_SQUARES) and rel_rank >= 4:
        own_defends_pawn = any(
            (board_after.piece_at(sq) and board_after.piece_at(sq).color == mover and board_after.piece_at(sq).piece_type == chess.PAWN)
            for sq in board_after.attackers(mover, to_sq)
        )
        enemy_pawn_attacks = any(
            (board_after.piece_at(sq) and board_after.piece_at(sq).color == opponent and board_after.piece_at(sq).piece_type == chess.PAWN)
            for sq in board_after.attackers(opponent, to_sq)
        )
        if own_defends_pawn and not enemy_pawn_attacks:
            labels.append("Ιππο-φυλάκιο")
            notes.append(f"Ο ίππος εγκαθίσταται σε ισχυρό φυλάκιο (outpost) στο {to_name}, προστατευμένος από πιόνι.")

    # 6. Early queen sortie warning
    if piece.piece_type == chess.QUEEN and phase == "opening" and not captured_type and rel_rank >= 4:
        labels.append("Πρόωρη βασίλισσα")
        notes.append("Η βασίλισσα βγαίνει νωρίς — πρόσεξε μήπως γίνει στόχος ανάπτυξης των αντίπαλων ελαφρών κομματιών.")

    # 7. Queen trade simplifying into endgame
    if captured_type == chess.QUEEN and piece.piece_type == chess.QUEEN:
        labels.append("Απλοποίηση / Φινάλε")
        notes.append("Η ανταλλαγή βασιλισσών μειώνει τον κίνδυνο επίθεσης στον βασιλιά και οδηγεί σε πιο τεχνικό φινάλε.")

    # 8. Pins
    pins = _creates_pin_on_valuable(board_after, move, mover)
    if pins:
        labels.append("Καρφί")
        notes.append(f"Δημιουργείς καρφί (pin) σε {', '.join(pins)}, δεσμεύοντας τις επιλογές του αντιπάλου.")

    # 9. Centralization in endgame
    if piece.piece_type == chess.KING and phase == "endgame" and (to_sq in CENTER_SQUARES or to_sq in EXTENDED_CENTER):
        labels.append("Ενεργός βασιλιάς")
        notes.append("Στο φινάλε ο βασιλιάς γίνεται επιθετικό κομμάτι — η κεντρικοποίησή του είναι καίρια.")

    # Keep concise & deduplicated
    unique_labels = list(dict.fromkeys(labels))[:3]
    unique_notes = list(dict.fromkeys(notes))[:2]
    return {
        "phase": phase,
        "phase_el": {"opening": "Άνοιγμα", "middlegame": "Μέσο παρτίδας", "endgame": "Φινάλε"}[phase],
        "labels_el": unique_labels,
        "notes_el": unique_notes,
        "pins": pins,
    }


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
    strategic = extract_strategic_themes(board_before, board_after, move, mover, captured_type)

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
        "strategic": strategic,
        "material_balance_after": material_balance(board_after, mover),
    }
