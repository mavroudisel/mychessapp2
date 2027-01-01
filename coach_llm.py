"""Tier 3 AI Coach Narrator: Gemini Flash with strict grounding & Greek rule-based fallback.

Design rules (from spec):
- Converts verified JSON facts from `tactical_detector.py` into 1-2 crisp educational
  sentences in Greek.
- Skips LLM calls for quiet/accurate moves where |eval_diff_cp| < 25 (unless mate,
  checkmate, or notable double attack occurs).
- Automatically falls back to deterministic Greek explanations when GEMINI_API_KEY
  is not configured or if the remote API times out/errors.
"""

from __future__ import annotations

import json
import os
from typing import Any

import requests

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
QUIET_EVAL_THRESHOLD_CP = 25

SYSTEM_INSTRUCTION = (
    "Είσαι ένας κορυφαίος προπονητής σκακιού (επιπέδου Take Take Take / IM) που μιλάει φυσικά, ζωντανά ελληνικά. "
    "Θα σου δοθούν ΕΠΑΛΗΘΕΥΜΕΝΑ JSON δεδομένα (facts + strategic themes) από το Stockfish και το python-chess. "
    "Γράψε 2 έως 3 καθαρές, εκπαιδευτικές προτάσεις στα ελληνικά που εξηγούν: "
    "(1) την ΠΡΑΓΜΑΤΙΚΗ ΣΤΡΑΤΗΓΙΚΗ ΙΔΕΑ/ΠΛΑΝΟ πίσω από την κίνηση (κέντρο, ανάπτυξη, ασφάλεια βασιλιά, "
    "ανοιχτή στήλη, ρήγμα πιονιών, φυλάκιο, καρφί, απλοποίηση σε φινάλε), "
    "(2) τη βαθμολογική/τακτική επίπτωση (cp ή ματ), και "
    "(3) ποιο θα ήταν το πιο συνεπές εναλλακτικό πλάνο αν υπάρχει καλύτερη κίνηση. "
    "ΑΠΑΓΟΡΕΥΕΤΑΙ να επινοήσεις κινήσεις ή απειλές που δεν υπάρχουν στα facts."
)


def _format_cp(cp: int) -> str:
    pawns = cp / 100.0
    sign = "+" if pawns >= 0 else ""
    return f"{sign}{pawns:.1f}"


def should_narrate(facts: dict[str, Any], force: bool = False) -> bool:
    """Return True for mistakes, tactics, OR meaningful strategic moves."""
    if force:
        return True
    if facts.get("is_checkmate") or facts.get("is_stalemate"):
        return True
    if facts.get("mate_after") is not None or facts.get("mate_before") is not None:
        return True
    if facts.get("double_attack_targets"):
        return True
    strategic = facts.get("strategic") or {}
    if strategic.get("notes_el"):
        return True
    return abs(int(facts.get("eval_diff_cp", 0))) >= QUIET_EVAL_THRESHOLD_CP


def generate_rule_based_comment(facts: dict[str, Any]) -> str:
    """Produce a clear, accurate Greek coaching explanation directly from verified facts."""
    san = facts.get("san", "")
    cls = facts.get("classification", "good")
    diff = int(facts.get("eval_diff_cp", 0))
    best_san = facts.get("best_move_san")
    best_line = facts.get("best_line_san") or []
    refutation = facts.get("refutation_line_san") or []
    hanging = facts.get("hanging_pieces_after") or []
    lost_castling = facts.get("lost_castling_right") or []
    swing = int(facts.get("refutation_material_swing", 0))
    double_targets = facts.get("double_attack_targets") or []
    mate_after = facts.get("mate_after")
    mate_before = facts.get("mate_before")
    strategic = facts.get("strategic") or {}
    strat_notes = strategic.get("notes_el") or []
    phase_el = strategic.get("phase_el") or ""

    if facts.get("is_checkmate"):
        return f"Ματ με την κίνηση {san}! Άψογη εκτέλεση και τερματισμός της παρτίδας."
    if facts.get("is_stalemate"):
        return f"Η {san} οδηγεί σε πατ (ισοπαλία) — αξιολόγησε αν σε συμφέρει να αποφύγεις την απλοποίηση."

    if mate_after is not None and mate_after < 0:
        moves_to_mate = abs(mate_after)
        tip = f" Προτιμότερη αμυντική προσπάθεια ήταν η {best_san}." if best_san and best_san != san else ""
        return f"Κρίσιμο λάθος! Με την {san} δέχεσαι αναγκαστικό ματ σε {moves_to_mate} κινήσεις.{tip}"

    if mate_before is not None and mate_before > 0 and (mate_after is None or mate_after < 0):
        tip = f" Η {best_san} οδηγούσε σε αναγκαστικό ματ." if best_san else ""
        return f"Με την {san} χάθηκε ένα νικηφόρο αναγκαστικό ματ.{tip}"

    parts: list[str] = []

    if cls in ("blunder", "mistake", "inaccuracy"):
        severity = {
            "blunder": f"Χοντρό λάθος με την {san} ({_format_cp(diff)}).",
            "mistake": f"Αστοχία με την {san} ({_format_cp(diff)}).",
            "inaccuracy": f"Μικρή ανακρίβεια με την {san} ({_format_cp(diff)}).",
        }[cls]
        parts.append(severity)

        if strat_notes:
            parts.append(f"Στόχος: {strat_notes[0]}")

        if hanging:
            top = hanging[0]
            verb = "μένει απροστάτευτος" if top["piece"] in ("N", "B", "R", "n", "b", "r") else "μένει απροστάτευτο"
            if top["piece"] in ("Q", "q"):
                verb = "μένει απροστάτευτη"
            if top.get("undefended"):
                parts.append(f"Τακτικά, ο/η {top['piece_name_el']} στο {top['square']} {verb}.")
            else:
                parts.append(f"Τακτικά, ο/η {top['piece_name_el']} στο {top['square']} δέχεται επίθεση από χαμηλότερης αξίας κομμάτι.")
        elif lost_castling:
            side_el = "μικρού" if "kingside" in lost_castling else "μεγάλου"
            parts.append(f"Χάνεις το δικαίωμα {side_el} ροκέ, αφήνοντας τον βασιλιά εκτεθειμένο στο κέντρο.")
        elif swing <= -2 and refutation:
            parts.append(f"Ο αντίπαλος τιμωρεί με {' '.join(refutation[:3])}, κερδίζοντας καθαρό υλικό.")
        elif refutation:
            parts.append(f"Κύρια απάντηση του αντιπάλου: {' '.join(refutation[:3])}.")

        if best_san and best_san != san:
            line_hint = f" ({' '.join(best_line[:3])})" if len(best_line) > 1 else ""
            parts.append(f"Καλύτερο στρατηγικό πλάνο ήταν η {best_san}{line_hint}.")

        return " ".join(parts[:4])

    # Positive / Strategic moves
    if double_targets and diff >= -30:
        targets_str = " και ".join(double_targets[:2])
        parts.append(f"Εξαιρετική τακτική! Η {san} δημιουργεί διπλή απειλή σε {targets_str}.")
    elif cls == "best" and best_san:
        phase_prefix = f" ({phase_el})" if phase_el else ""
        parts.append(f"Η {san} είναι η κορυφαία επιλογή του Stockfish{phase_prefix}.")
    elif diff > 25:
        parts.append(f"Πολύ δυνατή κίνηση η {san} ({_format_cp(diff)} στην αξιολόγηση), παίρνοντας καθαρή πρωτοβουλία.")
    elif facts.get("gives_check"):
        parts.append(f"Δυναμικό σαχ με την {san} που κρατάει τον αντίπαλο υπό πίεση.")
    elif facts.get("captured_piece_el"):
        parts.append(f"Καλή ανταλλαγή/σύλληψη ({facts['captured_piece_el']}) με την {san}.")
    elif facts.get("is_promotion"):
        parts.append(f"Προαγωγή πιονιού με την {san} — καθοριστικό υλικό πλεονέκτημα!")
    else:
        parts.append(f"Σταθερή κίνηση η {san} ({_format_cp(diff)}).")

    if strat_notes:
        parts.append(" ".join(strat_notes[:2]))
    elif best_line and len(best_line) >= 2 and best_san == san:
        parts.append(f"Η συνέχεια {' '.join(best_line[:3])} διατηρεί την πίεση.")

    return " ".join(parts[:3])


def generate_coach_comment(
    facts: dict[str, Any],
    api_key: str | None = None,
    model: str | None = None,
    force: bool = False,
    timeout: int = 12,
) -> dict[str, Any]:
    """Generate a Greek coaching explanation for verified tactical facts.

    Returns a dict:
        {
            "comment": str | None,
            "source": "gemini" | "rule_based" | "skipped",
            "skipped": bool,
        }
    """
    if not should_narrate(facts, force=force):
        return {"comment": None, "source": "skipped", "skipped": True}

    resolved_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
    resolved_model = (model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)).strip()

    if not resolved_key:
        return {
            "comment": generate_rule_based_comment(facts),
            "source": "rule_based",
            "skipped": False,
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{resolved_model}:generateContent"
    prompt = (
        "Εξήγησε την παρακάτω σκακιστική κίνηση σε 1-2 σύντομες προτάσεις στα ελληνικά, "
        "βασιζόμενος αποκλειστικά στα facts:\n"
        f"{json.dumps(facts, ensure_ascii=False)}"
    )
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 280,
        },
    }

    try:
        resp = requests.post(
            url,
            params={"key": resolved_key},
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            return {"comment": text, "source": "gemini", "skipped": False}
    except (requests.RequestException, KeyError, IndexError, ValueError):
        pass

    return {
        "comment": generate_rule_based_comment(facts),
        "source": "rule_based",
        "skipped": False,
    }
