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
    "Θα σου δοθούν ΕΠΑΛΗΘΕΥΜΕΝΑ JSON δεδομένα (facts + strategic themes + opening_db) από το Stockfish, το python-chess "
    "και τη βιβλιοθήκη PGN ανοιγμάτων. "
    "Γράψε 2 έως 3 καθαρές, εκπαιδευτικές προτάσεις στα ελληνικά που εξηγούν: "
    "(1) την ΠΡΑΓΜΑΤΙΚΗ ΣΤΡΑΤΗΓΙΚΗ ΙΔΕΑ/ΠΛΑΝΟ πίσω από την κίνηση (κέντρο, ανάπτυξη, ασφάλεια βασιλιά, "
    "ανοιχτή στήλη, ρήγμα πιονιών, φυλάκιο, καρφί, απλοποίηση σε φινάλε), "
    "(2) τη βαθμολογική/τακτική επίπτωση (cp ή ματ), και "
    "(3) ποιο θα ήταν το πιο συνεπές εναλλακτικό πλάνο αν υπάρχει καλύτερη κίνηση. "
    "Αν στα facts υπάρχει ξενόγλωσση σημείωση στο opening_db (π.χ. αγγλικά/γερμανικά), "
    "μετέφρασε και ενσωμάτωσε την ιδέα της φυσικά στα ελληνικά — ΜΗΝ αντιγράφεις ξενόγλωσσες προτάσεις. "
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
    odb = facts.get("opening_db") or {}
    if odb.get("moves") and int(odb.get("total_games", 0)) >= 5:
        return True
    return abs(int(facts.get("eval_diff_cp", 0))) >= QUIET_EVAL_THRESHOLD_CP


OPENING_NAMES_EL: list[tuple[str, str]] = [
    ("sicilian", "Σικελική Άμυνα"),
    ("italian", "Ιταλική Παρτίδα"),
    ("caro-kann", "Άμυνα Κάρο-Καν"),
    ("french", "Γαλλική Άμυνα"),
    ("ruy lopez", "Ισπανική Παρτίδα (Ruy Lopez)"),
    ("spanish", "Ισπανική Παρτίδα"),
    ("queen's gambit", "Γκαμπί της Βασίλισσας"),
    ("king's indian", "Ινδική Άμυνα του Βασιλιά"),
    ("nimzo-indian", "Νιμζοϊνδική Άμυνα"),
    ("london", "Σύστημα Λονδίνου"),
    ("scotch", "Σκωτσέζικη Παρτίδα"),
    ("scandinavian", "Σκανδιναβική Άμυνα"),
    ("petrov", "Άμυνα Πετρόφ"),
    ("slav", "Σλαβική Άμυνα"),
    ("english", "Αγγλικό Άνοιγμα"),
    ("reti", "Άνοιγμα Ρέτι"),
    ("pirc", "Άμυνα Πιρτς"),
    ("modern", "Μοντέρνα Άμυνα"),
    ("grunfeld", "Άμυνα Γκρούνφελντ"),
]


def _is_mostly_greek(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    greek = sum(1 for ch in letters if ("\u0370" <= ch <= "\u03ff") or ("\u1f00" <= ch <= "\u1fff"))
    return (greek / len(letters)) >= 0.45


def _opening_label_el(eco: str, opening: str) -> str:
    low = (opening or "").lower()
    for key, greek_name in OPENING_NAMES_EL:
        if key in low:
            return f"{greek_name} ({eco})" if eco else greek_name
    if eco:
        return f"θεωρία {eco}"
    return "κλασική θεωρία"


def generate_rule_based_comment(facts: dict[str, Any]) -> str:
    """Produce a smooth, cohesive Greek coaching paragraph directly from verified facts.

    Never leaks raw foreign-language (English/German) PGN annotations into Greek output.
    """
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
    odb = facts.get("opening_db") or {}

    if facts.get("is_checkmate"):
        return f"Ματ με την κίνηση {san}! Άψογη εκτέλεση που σφραγίζει οριστικά τη νίκη."
    if facts.get("is_stalemate"):
        return f"Η {san} οδηγεί σε πατ και ισοπαλία, οπότε αξίζει να δεις αν υπήρχε τρόπος να αποφύγεις την απλοποίηση."

    if mate_after is not None and mate_after < 0:
        moves_to_mate = abs(mate_after)
        tip = f" Η πιο ανθεκτική άμυνα θα ήταν η {best_san}." if best_san and best_san != san else ""
        return f"Κρίσιμη αστοχία, καθώς μετά την {san} ο αντίπαλος έχει αναγκαστικό ματ σε {moves_to_mate} κινήσεις.{tip}"

    if mate_before is not None and mate_before > 0 and (mate_after is None or mate_after < 0):
        tip = f" Με την {best_san} υπήρχε νικηφόρο αναγκαστικό ματ." if best_san else ""
        return f"Με την {san} χάθηκε μια μεγάλη ευκαιρία για αναγκαστικό ματ.{tip}"

    sentences: list[str] = []

    if cls in ("blunder", "mistake", "inaccuracy"):
        lead = {
            "blunder": f"Η {san} αποτελεί σοβαρό λάθος ({_format_cp(diff)} στην αξιολόγηση)",
            "mistake": f"Η {san} είναι μια αστοχία ({_format_cp(diff)})",
            "inaccuracy": f"Η {san} είναι μια μικρή ανακρίβεια ({_format_cp(diff)})",
        }[cls]
        if strat_notes:
            # Smoothly blend intention with drawback
            first_idea = strat_notes[0].rstrip(".")
            first_idea = first_idea[0].lower() + first_idea[1:] if len(first_idea) > 1 else first_idea.lower()
            sentences.append(f"{lead}: παρότι {first_idea}, τακτικά αφήνει περιθώριο αντίδρασης στον αντίπαλο.")
        else:
            sentences.append(f"{lead}.")

        if hanging:
            top = hanging[0]
            verb = "μένει απροστάτευτος" if top["piece"] in ("N", "B", "R", "n", "b", "r") else "μένει απροστάτευτο"
            if top["piece"] in ("Q", "q"):
                verb = "μένει απροστάτευτη"
            if top.get("undefended"):
                sentences.append(f"Συγκεκριμένα, ο/η {top['piece_name_el']} στο {top['square']} {verb} και γίνεται εύκολος στόχος.")
            else:
                sentences.append(f"Ο/Η {top['piece_name_el']} στο {top['square']} δέχεται επίθεση από κομμάτι χαμηλότερης αξίας.")
        elif lost_castling:
            side_el = "μικρού" if "kingside" in lost_castling else "μεγάλου"
            sentences.append(f"Επιπλέον, χάνεις το δικαίωμα {side_el} ροκέ, κρατώντας τον βασιλιά εκτεθειμένο.")
        elif swing <= -2 and refutation:
            sentences.append(f"Ο αντίπαλος μπορεί να το εκμεταλλευτεί με {' '.join(refutation[:3])}, κερδίζοντας καθαρό υλικό.")
        elif refutation:
            sentences.append(f"Η πιο δυνατή απάντηση του αντιπάλου είναι η {' '.join(refutation[:3])}.")

        if best_san and best_san != san:
            line_hint = f" (συνεχίζοντας {' '.join(best_line[:3])})" if len(best_line) > 1 else ""
            sentences.append(f"Καλύτερο στρατηγικό πλάνο εδώ ήταν η {best_san}{line_hint}.")

        return " ".join(sentences)

    # Positive / Strategic moves — ONE smooth cohesive paragraph
    if double_targets and diff >= -30:
        targets_str = " και ".join(double_targets[:2])
        sentences.append(f"Η {san} είναι μια εξαιρετική τακτική κίνηση που δημιουργεί διπλή απειλή σε {targets_str}.")
    elif cls == "best" and best_san:
        phase_txt = f" σε αυτή τη φάση ({phase_el.lower()})" if phase_el else ""
        sentences.append(f"Η {san} είναι η κορυφαία επιλογή του Stockfish{phase_txt}.")
    elif diff > 25:
        sentences.append(f"Πολύ δυνατή επιλογή η {san}, η οποία βελτιώνει τη θέση σου κατά {_format_cp(diff)} και σου δίνει την πρωτοβουλία.")
    elif facts.get("gives_check"):
        sentences.append(f"Δυναμικό σαχ με την {san} που περιορίζει τις επιλογές του αντιπάλου.")
    elif facts.get("captured_piece_el"):
        sentences.append(f"Εύστοχη σύλληψη ({facts['captured_piece_el']}) με την {san} που κρατάει τον έλεγχο της θέσης.")
    elif facts.get("is_promotion"):
        sentences.append(f"Η προαγωγή πιονιού με την {san} σφραγίζει αποφασιστικό υλικό πλεονέκτημα.")
    else:
        sentences.append(f"Η {san} είναι μια σταθερή και υγιής κίνηση ({_format_cp(diff)}).")

    if strat_notes:
        sentences.append(" ".join(strat_notes[:2]))

    # Smoothly weave Opening DB theory in pure Greek (never leak raw English/German!)
    if odb.get("moves"):
        top_m = odb["moves"][0]
        total_g = int(odb.get("total_games", 0))
        op_label = _opening_label_el(odb.get("eco", ""), odb.get("opening", ""))
        raw_cmt = (top_m.get("comment") or "").strip()
        if raw_cmt and _is_mostly_greek(raw_cmt):
            sentences.append(raw_cmt)
        elif total_g >= 5:
            move_num = int(facts.get("move_number", 1))
            show_op = move_num >= 3 and bool(odb.get("opening") or odb.get("eco"))
            src_txt = f" στην {op_label}" if show_op else ""
            played_match = next((m for m in odb["moves"] if m["san"] == san), None)
            alts = [m for m in odb["moves"] if m["san"] != san][:2]
            if played_match:
                alt_txt = ""
                if alts:
                    alt_txt = f", ενώ συχνές εναλλακτικές είναι οι {' / '.join(m['san'] for m in alts)}"
                sentences.append(
                    f"Αποτελεί δημοφιλή θεωρητική επιλογή{src_txt} ({played_match['share_pct']:.0f}%){alt_txt}."
                )
            elif alts:
                top_names = " και ".join(f"{m['san']} ({m['share_pct']:.0f}%)" for m in odb["moves"][:2])
                sentences.append(
                    f"Στη θεωρία{src_txt} προτιμώνται συνήθως οι {top_names}."
                )
    elif best_line and len(best_line) >= 2 and best_san == san and not strat_notes:
        sentences.append(f"Η προτεινόμενη συνέχεια {' '.join(best_line[:3])} διατηρεί αρμονικό συντονισμό.")

    return " ".join(sentences)


def _extract_usage(data: dict[str, Any]) -> dict[str, int]:
    meta = data.get("usageMetadata") or {}
    prompt_t = int(meta.get("promptTokenCount", 0) or 0)
    output_t = int(meta.get("candidatesTokenCount", 0) or 0)
    total_t = int(meta.get("totalTokenCount", prompt_t + output_t) or 0)
    return {"prompt_tokens": prompt_t, "output_tokens": output_t, "total_tokens": total_t}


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
            "usage": dict | None,
            "model": str,
        }
    """
    if not should_narrate(facts, force=force):
        return {"comment": None, "source": "skipped", "skipped": True, "usage": None, "model": ""}

    resolved_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
    resolved_model = (model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)).strip()

    if not resolved_key:
        return {
            "comment": generate_rule_based_comment(facts),
            "source": "rule_based",
            "skipped": False,
            "usage": None,
            "model": "",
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
            return {
                "comment": text,
                "source": "gemini",
                "skipped": False,
                "usage": _extract_usage(data),
                "model": resolved_model,
            }
    except (requests.RequestException, KeyError, IndexError, ValueError):
        pass

    return {
        "comment": generate_rule_based_comment(facts),
        "source": "rule_based",
        "skipped": False,
        "usage": None,
        "model": "",
    }


def generate_chat_reply(
    user_message: str,
    context: dict[str, Any],
    history: list[dict[str, str]] | None = None,
    lang: str = "el",
    api_key: str | None = None,
    model: str | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Interactive AI Chess Coach Q&A grounded strictly in Stockfish + python-chess facts."""
    resolved_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
    resolved_model = (model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)).strip()
    is_en = lang == "en"

    def _rule_based_chat() -> str:
        msg = (user_message or "").lower()
        best = context.get("best_move_san")
        line = " ".join((context.get("best_line_san") or [])[:4])
        ev = context.get("eval_white_cp", 0) / 100.0
        hanging = context.get("hanging_pieces") or []
        strat = (context.get("strategic_labels") or [])
        last_san = context.get("last_move_san")

        if any(w in msg for w in ("παίξω", "προτείν", "καλύτερ", "play", "best", "suggest", "move")):
            if best:
                if is_en:
                    return f"Stockfish prefers **{best}** (line: {line or best}). Eval is {ev:+.2f}."
                return f"Η κορυφαία πρόταση του Stockfish εδώ είναι η **{best}** (γραμμή: {line or best}). Η αξιολόγηση είναι {ev:+.2f}."
        if any(w in msg for w in ("απειλ", "κινδυν", "κρεμασ", "threat", "hang", "danger")):
            if hanging:
                h_txt = ", ".join(f"{h['piece_name_el']} ({h['square']})" for h in hanging[:3])
                return (
                    f"Watch out for exposed pieces: {h_txt}."
                    if is_en
                    else f"Πρόσεξε τα εκτεθειμένα κομμάτια: {h_txt}."
                )
            return (
                f"No immediate hanging pieces right now. Keep an eye on opponent's reply ({line or best or 'solid play'})."
                if is_en
                else f"Δεν υπάρχει άμεσα κρεμασμένο κομμάτι. Μείνε προσεκτικός στη συνέχεια ({line or best or 'σταθερή ανάπτυξη'})."
            )
        if any(w in msg for w in ("πλάν", "στρατηγ", "ιδέα", "plan", "strategy", "idea")):
            s_txt = ", ".join(strat) if strat else ("development & center control" if is_en else "ανάπτυξη και έλεγχος κέντρου")
            return (
                f"Key strategic themes here: {s_txt}. Best continuation: {best or '—'} (eval {ev:+.2f})."
                if is_en
                else f"Κύρια στρατηγικά θέματα εδώ: {s_txt}. Προτεινόμενη συνέχεια: {best or '—'} (αξιολόγηση {ev:+.2f})."
            )
        if last_san and any(w in msg for w in ("γιατί", "λάθος", "why", "mistake", "blunder")):
            return (
                f"After {last_san}, eval stands at {ev:+.2f}. Strongest continuation: {best or '—'} ({line or '—'})."
                if is_en
                else f"Μετά την {last_san}, η αξιολόγηση είναι {ev:+.2f}. Ισχυρότερη επιλογή/συνέχεια: {best or '—'} ({line or '—'})."
            )
        if is_en:
            return f"Current evaluation is {ev:+.2f}. Best move: {best or '—'} ({line or '—'}). Ask me about the plan, threats, or what to play next!"
        return f"Η τρέχουσα αξιολόγηση είναι {ev:+.2f}. Καλύτερη κίνηση: {best or '—'} ({line or '—'}). Ρώτησέ με για το πλάνο, τις απειλές ή τι να παίξεις!"

    if not resolved_key:
        return {
            "reply": _rule_based_chat(),
            "source": "rule_based",
            "usage": None,
            "model": "",
        }

    sys_txt = (
        "You are an engaging, IM-level chess coach (Take Take Take style) conversing with a student. "
        "Reply clearly in 2-4 sentences in English based STRICTLY on the verified Stockfish/python-chess position facts provided. "
        "Never invent illegal moves or phantom threats."
        if is_en
        else "Είσαι ένας φιλικός, έμπειρος προπονητής σκακιού (στυλ Take Take Take) που συζητάει ζωντανά με τον μαθητή του. "
        "Απάντησε σε 2-4 καθαρές, εκπαιδευτικές προτάσεις στα ελληνικά βασιζόμενος ΑΥΣΤΗΡΑ στα επαληθευμένα Stockfish/python-chess δεδομένα. "
        "ΑΠΑΓΟΡΕΥΕΤΑΙ να επινοήσεις παράνομες κινήσεις ή ανύπαρκτες απειλές."
    )

    contents: list[dict[str, Any]] = []
    for h in (history or [])[-6:]:
        role = "model" if h.get("role") == "assistant" else "user"
        txt = str(h.get("text") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt[:500]}]})
    contents.append(
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        f"Position facts (verified): {json.dumps(context, ensure_ascii=False)}\n\n"
                        f"Student question: {user_message.strip()[:400]}"
                    )
                }
            ],
        }
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{resolved_model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": sys_txt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.45, "maxOutputTokens": 320},
    }
    try:
        resp = requests.post(url, params={"key": resolved_key}, json=payload, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        cands = data.get("candidates") or []
        parts = cands[0].get("content", {}).get("parts", []) if cands else []
        text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            return {
                "reply": text,
                "source": "gemini",
                "usage": _extract_usage(data),
                "model": resolved_model,
            }
    except (requests.RequestException, KeyError, IndexError, ValueError):
        pass

    return {
        "reply": _rule_based_chat(),
        "source": "rule_based",
        "usage": None,
        "model": "",
    }
