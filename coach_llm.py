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
    "Είσαι ένας φιλικός, έμπειρος προπονητής σκακιού που μιλάει φυσικά ελληνικά. "
    "Θα σου δοθούν ΕΠΑΛΗΘΕΥΜΕΝΑ JSON δεδομένα (facts) από το Stockfish και το python-chess. "
    "Γράψε αυστηρά 1 έως 2 σύντομες, καθαρές και εκπαιδευτικές προτάσεις στα ελληνικά "
    "που εξηγούν ΓΙΑΤΙ η κίνηση ήταν καλή ή κακή και τι ήταν προτιμότερο. "
    "ΑΠΑΓΟΡΕΥΕΤΑΙ να επινοήσεις κινήσεις, απειλές ή κομμάτια που δεν υπάρχουν στα facts."
)


def _format_cp(cp: int) -> str:
    pawns = cp / 100.0
    sign = "+" if pawns >= 0 else ""
    return f"{sign}{pawns:.1f}"


def should_narrate(facts: dict[str, Any], force: bool = False) -> bool:
    """Return False for minor fluctuations where |eval_diff_cp| < 25."""
    if force:
        return True
    if facts.get("is_checkmate") or facts.get("is_stalemate"):
        return True
    if facts.get("mate_after") is not None or facts.get("mate_before") is not None:
        return True
    if facts.get("double_attack_targets"):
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

    if facts.get("is_checkmate"):
        return f"Ματ με την κίνηση {san}! Άψογο φινάλε στην παρτίδα."
    if facts.get("is_stalemate"):
        return f"Η {san} οδηγεί σε πατ (ισοπαλία), σώζοντας ή χάνοντας τη νίκη ανάλογα με την αξιολόγηση."

    if mate_after is not None and mate_after < 0:
        moves_to_mate = abs(mate_after)
        tip = f" Προτιμότερη ήταν η {best_san}." if best_san and best_san != san else ""
        return f"Προσοχή! Με την {san} δέχεσαι αναγκαστικό ματ σε {moves_to_mate} κινήσεις.{tip}"

    if mate_before is not None and mate_before > 0 and (mate_after is None or mate_after < 0):
        tip = f" Η {best_san} οδηγούσε σε νικηφόρο ματ." if best_san else ""
        return f"Με την {san} χάθηκε ένα αναγκαστικό ματ.{tip}"

    if double_targets and diff >= -30:
        targets_str = " και ".join(double_targets[:2])
        return f"Εξαιρετική τακτική! Η {san} δημιουργεί διπλή απειλή σε {targets_str}."

    if cls in ("blunder", "mistake", "inaccuracy"):
        parts: list[str] = []
        severity = {
            "blunder": f"Χοντρό λάθος με την {san} ({_format_cp(diff)}).",
            "mistake": f"Αστοχία με την {san} ({_format_cp(diff)}).",
            "inaccuracy": f"Μικρή ανακρίβεια με την {san} ({_format_cp(diff)}).",
        }[cls]
        parts.append(severity)

        if hanging:
            top = hanging[0]
            verb = "μένει απροστάτευτος" if top["piece"] in ("N", "B", "R", "n", "b", "r") else "μένει απροστάτευτο"
            if top["piece"] in ("Q", "q"):
                verb = "μένει απροστάτευτη"
            if top.get("undefended"):
                parts.append(f"Ο/Η {top['piece_name_el']} στο {top['square']} {verb}.")
            else:
                parts.append(f"Ο/Η {top['piece_name_el']} στο {top['square']} δέχεται επίθεση από χαμηλότερης αξίας κομμάτι.")
        elif lost_castling:
            side_el = "μικρού" if "kingside" in lost_castling else "μεγάλου"
            parts.append(f"Χάνεις το δικαίωμα {side_el} ροκέ χωρίς λόγο.")
        elif swing <= -2 and refutation:
            parts.append(f"Ο αντίπαλος μπορεί να τιμωρήσει με {' '.join(refutation[:3])}, κερδίζοντας υλικό.")
        elif refutation:
            parts.append(f"Κύρια απάντηση: {' '.join(refutation[:3])}.")

        if best_san and best_san != san:
            line_hint = f" ({' '.join(best_line[:3])})" if len(best_line) > 1 else ""
            parts.append(f"Καλύτερη επιλογή ήταν η {best_san}{line_hint}.")

        return " ".join(parts[:3])

    if facts.get("is_castle"):
        return f"Ορθή επιλογή η {san}: ασφαλίζεις τον βασιλιά και συνδέεις τους πύργους."
    if facts.get("is_promotion"):
        return f"Προαγωγή πιονιού με την {san} — καθοριστικό υλικό πλεονέκτημα!"
    if facts.get("gives_check") and diff >= -25:
        return f"Δυναμικό σαχ με την {san} που κρατάει την πρωτοβουλία."
    if facts.get("captured_piece_el") and diff >= -25:
        return f"Καλή ανταλλαγή/σύλληψη ({facts['captured_piece_el']}) με την {san}."
    if diff > 25:
        return f"Πολύ δυνατή κίνηση η {san} ({_format_cp(diff)} στην αξιολόγηση), βελτιώνοντας αισθητά τη θέση σου."
    if cls == "best" and best_san:
        return f"Η {san} είναι η κορυφαία επιλογή του Stockfish σε αυτή τη θέση."

    return f"Σταθερή κίνηση η {san} ({_format_cp(diff)})."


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
            "temperature": 0.35,
            "maxOutputTokens": 180,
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
