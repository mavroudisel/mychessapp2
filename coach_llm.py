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
import re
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
    "μετέφρασε και ενσωμάτωσε την ουσιαστική σκακιστική της ιδέα φυσικά σε ΕΝΙΑΙΑ ελληνική παράγραφο "
    "(ΜΗΝ αντιγράφεις ξενόγλωσσες προτάσεις) και πρόσθεσε στο τέλος της παραγράφου `(from database)`. "
    "Αποφεύγε ξερά ποσοστά — δίνε ουσιαστική σκακιστική ανάλυση (δομή πιονιών, στόχοι, σχέδια και των δύο πλευρών). "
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
    ("najdorf", "Σικελική Νάιντορφ"),
    ("paulsen", "Σικελική Πωλσέν"),
    ("sicilian", "Σικελική Άμυνα"),
    ("italian", "Ιταλική Παρτίδα"),
    ("caro-kann", "Άμυνα Κάρο-Καν"),
    ("french", "Γαλλική Άμυνα"),
    ("ruy lopez", "Ισπανική Παρτίδα (Ruy Lopez)"),
    ("spanish", "Ισπανική Παρτίδα"),
    ("queen's gambit", "Γκαμπί της Βασίλισσας"),
    ("king's indian", "Ινδική Άμυνα του Βασιλιά"),
    ("nimzo-indian", "Νιμζοϊνδική Άμυνα"),
    ("jobava london", "Σύστημα Jobava London"),
    ("london", "Σύστημα Λονδίνου"),
    ("trompowsky", "Επίθεση Τρομπόφσκι"),
    ("torre", "Επίθεση Τόρε"),
    ("catalan", "Καταλανική"),
    ("scotch", "Σκωτσέζικη Παρτίδα"),
    ("scandinavian", "Σκανδιναβική Άμυνα"),
    ("petrov", "Άμυνα Πετρόφ"),
    ("philidor", "Άμυνα Φίλιντορ"),
    ("slav", "Σλαβική Άμυνα"),
    ("english", "Αγγλικό Άνοιγμα"),
    ("reti", "Άνοιγμα Ρέτι"),
    ("pirc", "Άμυνα Πιρτς"),
    ("modern", "Μοντέρνα Άμυνα"),
    ("grunfeld", "Άμυνα Γκρούνφελντ"),
]

_NOISE_COMMENT_PATTERNS = re.compile(
    r"(round\s+\d+\s+results|wer bin ich|frauen-nationalmannschaft|my name is|"
    r"all my life|est le\s+\d+[eè]me\s+joueur|olympiades|divided into\s+\d+\s+major|"
    r"as i wrote about in the introduction|after a couple of minutes thought|"
    r"analysed in the chapter on|1\.?\s*gm\s+[a-z]|½\s*-\s*½\s*gm|"
    r"we are examining|model game|in this game are exemplar|"
    r"caused headaches for thousands|not related to us,?\s*but in general)",
    re.IGNORECASE,
)

_TRAILING_RESULT_RE = re.compile(r"\s+(?:1-0|0-1|1/2-1/2)\s+.*$")
_MOVE_MENTION_RE = re.compile(
    r"\b(?:O-O-O|O-O|[a-h][1-8]-[a-h][1-8]|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]\+?"
    r"|[a-h]x[a-h][1-8]|[a-h][3-6])\b"
)

# Multilingual (EN / DE / FR) PGN commentary theme matchers -> nuanced Greek phrases
_PGN_THEME_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(space|raumvorteil|raum|espace)\b", re.I), "κερδίζει πολύτιμο χώρο στη σκακιέρα"),
    (re.compile(r"(pressure.*cent(?:er|re)|druck.*zentrum|grab the cent(?:er|re)|engage in the cent(?:er|re)|control.*cent(?:er|re)|counterstrike|breaking? in the cent(?:er|re)|zentrum)", re.I), "ασκεί ενεργή πίεση και αντεπίθεση στο κέντρο"),
    (re.compile(r"(läufer wird direkt befragt|entscheidung zu erzwingen|question.*bishop|force.*decision|ask.*question)", re.I), "πιέζει άμεσα τον αξιωματικό αναγκάζοντας τον αντίπαλο να πάρει θέση"),
    (re.compile(r"(doesn'?t close.*bishop|bishop pair|läuferpaar|fianchetto|open.*diagonal|activate.*bishop)", re.I), "διατηρεί ενεργούς τους αξιωματικούς με ανοιχτές διαγωνίους"),
    (re.compile(r"(transpos|übergehen|umstell|move[- ]order|same positions)", re.I), "αφήνει ανοιχτή τη μετάθεση σε συγγενείς θεωρητικές διατάξεις"),
    (re.compile(r"(flexible|flexibel|doesn'?t commit|postpone)", re.I), "κρατά τη διάταξη ευέλικτη χωρίς πρόωρη δέσμευση"),
    (re.compile(r"(most fighting|sharp|scharf|spannend|dynamic|dynamisch|double[- ]edged|ambitious)", re.I), "οδηγεί σε ιδιαίτερα μαχητικές και δυναμικές θέσεις"),
    (re.compile(r"(pressure is building|attack|angriff|initiative|shakes.*position|decisive space)", re.I), "χτίζει επιθετική πίεση και διατηρεί την πρωτοβουλία"),
    (re.compile(r"(prevent|verhindern|avoid|prophylac|stops? )", re.I), "λειτουργεί προληπτικά, περιορίζοντας τις ενεργές ιδέες του αντιπάλου"),
    (re.compile(r"(safely castled|castle|rochade|king safety|könig)", re.I), "στηρίζεται στην ασφάλεια του βασιλιά για να περάσει σε ενεργή δράση"),
    (re.compile(r"(endgame|endspiel|lucena|cannot reach the corner|simplif|exchange|trade|tausch)", re.I), "έχει ξεκάθαρη κατεύθυνση προς τεχνική απλοποίηση ή φινάλε"),
    (re.compile(r"(critical position|kritisch|most indicated|meistgespielte|most played|time for an improvement|verbesserung)", re.I), "αποτελεί κρίσιμη καμπή για την επιλογή πλάνου και των δύο πλευρών"),
    (re.compile(r"(inferior|premature|weakness|schwäche|overextend|isolated)", re.I), "στοχεύει στην εκμετάλλευση πρόωρης κίνησης ή δομικής αδυναμίας"),
    (re.compile(r"(queenside|damenflügel|b-pawn|c-file|b7-b5|a2-a4)", re.I), "ενισχύει το πλάνο επέκτασης ή αντεπίθεσης στην πτέρυγα της βασίλισσας"),
    (re.compile(r"(kingside|königsflügel|f-file|g-pawn|h-pawn)", re.I), "προετοιμάζει δράση και πίεση στην πτέρυγα του βασιλιά"),
    (re.compile(r"(balanced|ausgeglichen|quick draw|remis|equal)", re.I), "κρατά τη θέση πρακτικά ισορροπημένη"),
    (re.compile(r"(cent(?:er|re) is very stable|solid|solide|reliable|robust)", re.I), "εδραιώνει σταθερή και ανθεκτική δομή"),
    (re.compile(r"(develops? a knight|develop|entwicklung|towards the cent(?:er|re)|tempo)", re.I), "συνδυάζει ορθολογική ανάπτυξη με διεκδίκηση κέντρου"),
    (re.compile(r"(unterschiedliche strukturen|different structures|structure|struktur)", re.I), "διαμορφώνει χαρακτηριστική δομή πιονιών με ξεχωριστά πλάνα μεσοπαιχνιδιού"),
    (re.compile(r"(counterplay|gegenspiel|revers|asymmetr)", re.I), "προσφέρει ζωντανό, ασύμμετρο αντιπαιχνίδι"),
    (re.compile(r"(advance of the [a-h]-pawn|thrust|vorstoß)", re.I), "αυτή η δυναμική προώθηση πιονιού κλονίζει τον συντονισμό του αντιπάλου"),
    (re.compile(r"(vast masses of theory|vast amounts of theory|memorisation|main line|hauptvariante)", re.I), "ανήκει στις απαιτητικές κύριες γραμμές όπου μετρά η ακρίβεια στη σειρά κινήσεων"),
]


def _stable_pick(seed: str, options: list[str]) -> str:
    idx = sum((i + 1) * ord(ch) for i, ch in enumerate(seed)) % len(options)
    return options[idx]


def clean_pgn_comment(raw: str) -> str:
    """Clean markup artifacts and discard tournament bios/results/move-dumps."""
    if not raw:
        return ""
    txt = re.sub(r"\[%[^\]]*\]", "", raw)
    txt = re.sub(r"@@(?:Start|End)Bracket@@", " ", txt)
    txt = txt.replace("[#]", " ").replace("[!]", " ")
    txt = _TRAILING_RESULT_RE.sub("", txt)
    txt = " ".join(txt.split()).strip(" \"'")
    if len(txt) < 18:
        return ""
    if _NOISE_COMMENT_PATTERNS.search(txt):
        return ""
    # Reject pure move lists (e.g. "1...h4 2.gxf6 gxf6 3.g7+")
    tokens = txt.split()
    move_like = sum(1 for t in tokens if re.match(r"^(?:\d+\.+)?(?:O-O(?:-O)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8]|1-0|0-1)", t))
    if len(tokens) >= 4 and (move_like / len(tokens)) >= 0.65:
        return ""
    # Reject fragments with almost no alphabetic words
    alpha_words = [t for t in tokens if re.search(r"[A-Za-zΑ-Ωα-ωÄÖÜäöüßéèêà]{3,}", t)]
    if len(alpha_words) < 3:
        return ""
    return txt[:300]


def _extract_named_openings_el(text: str) -> list[str]:
    low = text.lower()
    found: list[str] = []
    for key, label in OPENING_NAMES_EL:
        if key in low and label not in found:
            found.append(label)
        if len(found) >= 2:
            break
    return found


def _extract_referenced_moves(text: str, exclude_san: str) -> list[str]:
    seen: list[str] = []
    ex = exclude_san.rstrip("+#!?")
    for m in _MOVE_MENTION_RE.findall(text):
        norm = m.rstrip("+#!?")
        if norm == ex or norm in seen:
            continue
        if len(norm) < 2:
            continue
        seen.append(m)
        if len(seen) >= 2:
            break
    return seen


def _adapt_pgn_comment_to_greek(
    raw_cmt: str,
    san: str,
    eco: str,
    opening: str,
    is_alternative: bool = False,
    existing_text: str = "",
) -> str | None:
    """Convert a real PGN comment (EL/EN/DE/FR) into crisp, varied Greek coaching prose."""
    cleaned = clean_pgn_comment(raw_cmt)
    if not cleaned:
        return None
    if _is_mostly_greek(cleaned):
        prefix = f"Εναλλακτικά, για την {san}: " if is_alternative else ""
        return f"{prefix}{cleaned} (from database)"

    themes: list[str] = []
    for pattern, phrase in _PGN_THEME_RULES:
        if pattern.search(cleaned) and phrase not in themes:
            themes.append(phrase)
        if len(themes) >= 2:
            break

    low_existing = existing_text.lower()
    openings_mentioned = [
        lbl for lbl in _extract_named_openings_el(cleaned)
        if lbl.lower() not in low_existing
    ]
    ref_moves = [
        mv for mv in _extract_referenced_moves(cleaned, san)
        if f" {mv.lower()}" not in f" {low_existing}" and f"({mv.lower()}" not in low_existing
    ]
    if not themes and not openings_mentioned and not ref_moves:
        return None

    seed = f"{san}:{eco}:{cleaned[:24]}"
    parts: list[str] = []

    if is_alternative:
        lead = _stable_pick(
            seed,
            [
                f"Στις αναλυμένες παρτίδες προτείνεται συχνά η {san}, η οποία",
                f"Μια ουσιαστική εναλλακτική είναι η {san}, καθώς",
                f"Στη θεωρία της θέσης ξεχωρίζει η {san}, αφού",
            ],
        )
    else:
        lead = _stable_pick(
            seed,
            [
                f"Η ιδέα πίσω από την {san} είναι ότι",
                f"Με την {san} ακολουθείς ένα ξεκάθαρο πλάνο: η κίνηση",
                f"Αναλυτικά, η {san}",
                f"Στη συγκεκριμένη θέση η {san}",
            ],
        )

    if themes:
        joined_themes = f"{themes[0]} και ταυτόχρονα {themes[1]}" if len(themes) == 2 else themes[0]
        parts.append(f"{lead} {joined_themes}.")
    elif openings_mentioned:
        parts.append(f"{lead} παραπέμπει σε ιδέες συγγενείς με {openings_mentioned[0]}.")

    extras: list[str] = []
    if openings_mentioned and themes:
        extras.append(f"συγγενές πλαίσιο: {', '.join(openings_mentioned)}")
    if ref_moves:
        mv_txt = " και ".join(ref_moves)
        extras.append(
            _stable_pick(
                seed + ":mv",
                [
                    f"βασικές συνέχειες/αναφορές της ανάλυσης είναι {mv_txt}",
                    f"κινήσεις-κλειδιά που συνδέονται εδώ είναι {mv_txt}",
                ],
            )
        )
    if extras:
        parts.append(extras[0][0].upper() + extras[0][1:] + (f" — {extras[1]}." if len(extras) > 1 else "."))

    return " ".join(parts) + " (from database)"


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


# Rich analytical opening ideas in Greek (keyed by SAN + ply window)
OPENING_IDEAS_EL: dict[tuple[int, str, str], str] = {
    (1, "white", "e4"): (
        "Με το e4 ανοίγεις άμεσα τις διαγωνίους της βασίλισσας και του αξιωματικού στο f1, διεκδικείς το τετράγωνο d5 "
        "και στοχεύεις σε γρήγορη ανάπτυξη με επιθετικές προοπτικές γύρω από το κέντρο και το f7."
    ),
    (1, "white", "d4"): (
        "Με το d4 διεκδικείς σταθερό κέντρο με υποστήριξη της βασίλισσας, προετοιμάζοντας τον έλεγχο του e5 "
        "και συνήθως πιο μακροπρόθεσμα, θεσιακά πλάνα γύρω από το c4."
    ),
    (1, "white", "c4"): (
        "Το Αγγλικό Άνοιγμα (c4) ασκεί πλευρική πίεση στο d5 και κρατά ευέλικτη τη δομή σου, "
        "με συχνές μεταθέσεις σε Γκαμπί της Βασίλισσας ή σε Σικελική με ανάποδα χρώματα."
    ),
    (1, "white", "Nf3"): (
        "Η ανάπτυξη Nf3 ελέγχει ευέλικτα τα e5 και d4 χωρίς να δεσμεύει ακόμα τα κεντρικά πιόνια, "
        "κρατώντας ανοιχτές τις επιλογές για Ρέτι, Καταλανική ή κλασικό d4."
    ),
    (1, "black", "c5"): (
        "Η Σικελική Άμυνα (c5) είναι η πιο μαχητική απάντηση στο e4: παλεύει ασύμμετρα για το κέντρο "
        "ελέγχοντας το d4, δημιουργεί ημιανοιχτή στήλη c για μελλοντική αντεπίθεση στην πτέρυγα της βασίλισσας "
        "και αποφεύγει τη συμμετρία."
    ),
    (1, "black", "e5"): (
        "Με το e5 απαντάς συμμετρικά στο κέντρο, εμποδίζεις την εύκολη επέκταση d4 και ανοίγεις "
        "τις γραμμές για τα δικά σου ελαφρά κομμάτια (Nf6, Bc5/Be7)."
    ),
    (1, "black", "c6"): (
        "Η Κάρο-Καν (c6) χτίζει πολύ στέρεη δομή: προετοιμάζει το d5 με υποστήριξη πιονιού, "
        "διατηρώντας ανοιχτή την έξοδο για τον λευκοτετράγωνο αξιωματικό πριν παιχτεί το e6."
    ),
    (1, "black", "e6"): (
        "Η Γαλλική Άμυνα (e6) στοχεύει σε αντεπίθεση με d5 κρατώντας κλειστό και ανθεκτικό κέντρο, "
        "με βασικό μακροπρόθεσμο πλάνο το ρήγμα c5 και πίεση στο d4."
    ),
    (1, "black", "d5"): (
        "Με το d5 αμφισβητείς άμεσα το λευκό κέντρο, δημιουργώντας γρήγορα ένταση και ανοιχτούς δρόμους "
        "για την ανάπτυξη των κομματιών σου."
    ),
    (1, "black", "Nf6"): (
        "Η κίνηση Nf6 αναπτύσσει δυναμικά τον ίππο, ελέγχει το e4 και αποτρέπει την άνετη δημιουργία "
        "ιδανικού κέντρου e4+d4, αφήνοντας ανοιχτές επιλογές για Ινδικά ή Νιμζοϊνδικά συστήματα."
    ),
    (2, "white", "Nf3"): (
        "Ο ίππος στο f3 πιέζει αμέσως το e5, ελέγχει το d4 και προετοιμάζει το μικρό ροκέ — "
        "αποτελεί τη φυσικότερη ανάπτυξη που συνδυάζει άμυνα και πρωτοβουλία."
    ),
    (2, "black", "Nc6"): (
        "Το Nc6 υπερασπίζεται το e5 με ταυτόχρονη ανάπτυξη και ενισχύει τον έλεγχο στο d4, "
        "θέτοντας τις βάσεις για Ιταλική, Ισπανική ή Σκωτσέζικη."
    ),
    (2, "white", "c4"): (
        "Το Γκαμπί της Βασίλισσας (c4) αμφισβητεί πλευρικά το πιόνι στο d5 για να αποκτήσεις "
        "ισχυρότερη κεντρική παρουσία (e4) και ανοιχτή στήλη c για τον πύργο."
    ),
    (2, "white", "Bf4"): (
        "Το Σύστημα Λονδίνου (Bf4) βγάζει τον αξιωματικό έξω από την αλυσίδα πιονιών πριν το e3, "
        "χτίζοντας ανθεκτική πυραμίδα με μακροπρόθεσμο έλεγχο στο e5."
    ),
    (3, "white", "Bc4"): (
        "Με το Bc4 σημαδεύεις την πιο ευαίσθητη τετραγωνική αδυναμία των Μαύρων (f7), "
        "προετοιμάζεις άμεσο ροκέ και δημιουργείς τακτικές δυνατότητες γύρω από c3–d4 ή Ng5."
    ),
    (3, "white", "Bb5"): (
        "Η Ισπανική Παρτίδα (Bb5) ασκεί μακροχρόνια πίεση στον υπερασπιστή του e5 (τον ίππο στο c6), "
        "αποφεύγοντας τις βιαστικές ανταλλαγές και προετοιμάζοντας σταδιακή κυριαρχία στο κέντρο."
    ),
    (3, "black", "Bc5"): (
        "Το Bc5 αναπτύσσει ενεργά τον αξιωματικό στοχεύοντας το f2, επιταχύνει το ροκέ "
        "και δημιουργεί δυναμική αντιπαράθεση στη διαγώνιο a7–g1."
    ),
    (3, "black", "Nf6"): (
        "Το Nf6 επιτίθεται αμέσως στο e4, αναγκάζοντας τα Λευκά να αποφασίσουν ανάμεσα σε υπεράσπιση "
        "(Nc3/d3) ή πιο οξεία κεντρική μάχη (d4/Ng5)."
    ),
    (3, "white", "d4"): (
        "Το d4 ανοίγει αμέσως το κέντρο και διεκδικεί ρευστό παιχνίδι κομματιών, προσφέροντας γρήγορη "
        "ανάπτυξη των αξιωματικών και πίεση σε e5 ή d4."
    ),
    (4, "white", "Ba4"): (
        "Στην Ισπανική Παρτίδα το Ba4 διατηρεί την πίεση στον ίππο c6 και στον έλεγχο του e5, "
        "αφήνοντας ανοιχτές τις προοπτικές για c3–d4 και Re1."
    ),
    (4, "black", "Nf6"): (
        "Το Nf6 αναπτύσσεται ενεργά και ασκεί άμεση αντιπίεση στο πιόνι e4, κρατώντας τη μάχη "
        "στο κέντρο ανοιχτή και δυναμική."
    ),
    (5, "white", "O-O"): (
        "Το μικρό ροκέ ασφαλίζει εγκαίρως τον βασιλιά και φέρνει τον πύργο στη στήλη f/e, "
        "προετοιμάζοντας κεντρική δράση με Re1 και d4."
    ),
}


def _describe_db_context_el(
    played_match: dict[str, Any] | None,
    odb: dict[str, Any],
    eco: str,
    opening: str,
    move_num: int = 0,
    existing_text: str = "",
) -> str:
    """Build varied, non-repetitive database insight prioritizing real PGN comments."""
    moves = odb.get("moves") or []
    if not moves:
        return ""

    # 1. Prefer the real PGN comment attached to the EXACT move played
    if played_match and played_match.get("comment"):
        adapted = _adapt_pgn_comment_to_greek(
            played_match["comment"],
            played_match["san"],
            eco,
            opening,
            is_alternative=False,
            existing_text=existing_text,
        )
        if adapted:
            return adapted

    # 2. Otherwise, check if the top theory move has a real clean PGN comment
    top_m = moves[0]
    if played_match is None and top_m.get("comment"):
        adapted_alt = _adapt_pgn_comment_to_greek(
            top_m["comment"],
            top_m["san"],
            eco,
            opening,
            is_alternative=True,
            existing_text=existing_text,
        )
        if adapted_alt:
            return adapted_alt

    # 3. Fallback when NO usable prose comment exists: rich, varied context (ECO, Elo, alternatives)
    total_games = int(odb.get("total_games", 0))
    if total_games < 3:
        return ""

    target = played_match or top_m
    san_t = target["san"]
    seed = f"{san_t}:{eco}:{total_games}"
    # Avoid misleading single-game ECO labels on moves 1-2
    op_lbl = _opening_label_el(eco, opening) if (move_num >= 3 and (eco or opening)) else ""
    avg_elo = target.get("avg_elo")
    elo_txt = f" (μέσος όρος ~{avg_elo} Elo)" if avg_elo and int(avg_elo) >= 1800 else ""
    alts = [m["san"] for m in moves if m["san"] != san_t][:2]

    if played_match is None:
        if alts:
            return _stable_pick(
                seed,
                [
                    f"Σε παρόμοιες θέσεις ({op_lbl or 'θεωρία'}{elo_txt}) δοκιμάζονται πιο συχνά οι {san_t} και {alts[0]} (from database).",
                    f"Αξίζει να συγκρίνεις αυτή την επιλογή με τη συνηθισμένη {san_t} ή τη {alts[0]}{elo_txt} (from database).",
                ],
            )
        return f"Η {san_t} αποτελεί τη συνηθέστερη συνέχεια σε παρτίδες{elo_txt} ({op_lbl or 'κλασικό πλαίσιο'}) (from database)."

    w = float(target.get("white_win_pct", 0.0))
    d = float(target.get("draw_pct", 0.0))
    b = float(target.get("black_win_pct", 0.0))
    alt_phrase = f" — αν προτιμάς διαφορετικό ρυθμό, δες {' ή '.join(alts)}" if alts else ""

    if d >= 34:
        return _stable_pick(
            seed,
            [
                f"Στο πλαίσιο {op_lbl or 'της θέσης'} η {san_t} οδηγεί σε σφιχτές, ισορροπημένες δομές{elo_txt}{alt_phrase} (from database).",
                f"Η {san_t} επιλέγεται συχνά για σταθερότητα και μικρό ρίσκο{elo_txt}{alt_phrase} (from database).",
            ],
        )
    if w >= b + 16:
        ctx = f" ({op_lbl})" if op_lbl else ""
        return _stable_pick(
            seed,
            [
                f"Σε καταγεγραμμένες παρτίδες{elo_txt}, τα Λευκά πετυχαίνουν καλύτερα αποτελέσματα μετά την {san_t}{alt_phrase} (from database).",
                f"Η {san_t} δίνει συνήθως ευκολότερο παιχνίδι στα Λευκά{ctx}{alt_phrase} (from database).",
            ],
        )
    if b >= w + 16:
        return _stable_pick(
            seed,
            [
                f"Τα Μαύρα βρίσκουν καλές πρακτικές ευκαιρίες εδώ μετά την {san_t}{elo_txt}{alt_phrase} (from database).",
                f"Ιστορικά, η {san_t} αποδίδει εξαιρετικά για την πλευρά των Μαύρων{elo_txt}{alt_phrase} (from database).",
            ],
        )
    return _stable_pick(
        seed,
        [
            f"Κλασική επιλογή στο {op_lbl or 'άνοιγμα'} με μοιρασμένες προοπτικές{elo_txt}{alt_phrase} (from database).",
            f"Η {san_t} κρατάει ζωντανό το παιχνίδι και για τις δύο πλευρές{elo_txt}{alt_phrase} (from database).",
            f"Δοκιμασμένη συνέχεια{elo_txt} που διατηρεί την ένταση της θέσης{alt_phrase} (from database).",
        ],
    )


def generate_rule_based_comment(facts: dict[str, Any]) -> str:
    """Produce a rich, cohesive Greek coaching paragraph directly from verified facts."""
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
    move_num = int(facts.get("move_number", 0))
    mover_color = facts.get("color", "white")
    odb = facts.get("opening_db") or {}

    if facts.get("is_checkmate"):
        return f"Ματ με την κίνηση {san}! Άψογη εκτέλεση που σφραγίζει οριστικά τη νίκη."
    if facts.get("is_stalemate"):
        return f"Η {san} οδηγεί σε πατ και ισοπαλία — αξίζει να δεις αν υπήρχε τρόπος να διατηρήσεις την ένταση και να κερδίσεις."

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

        if odb.get("moves"):
            top_db = odb["moves"][0]
            if top_db["san"] != san:
                alt_cmt = _adapt_pgn_comment_to_greek(
                    top_db.get("comment") or "",
                    top_db["san"],
                    odb.get("eco") or "",
                    odb.get("opening") or "",
                    is_alternative=True,
                )
                if alt_cmt:
                    sentences.append(alt_cmt)
                elif int(odb.get("total_games", 0)) >= 5:
                    sentences.append(f"Στη βάση των καταγεγραμμένων παρτίδων προτιμάται συχνότερα η {top_db['san']} (from database).")

        return " ".join(sentences)

    # Rich curated opening insight when available
    opening_idea = OPENING_IDEAS_EL.get((move_num, mover_color, san))

    if double_targets and diff >= -30:
        targets_str = " και ".join(double_targets[:2])
        sentences.append(f"Η {san} είναι εξαιρετική τακτική κίνηση που δημιουργεί διπλή απειλή σε {targets_str}, κερδίζοντας καθαρή πρωτοβουλία.")
    elif opening_idea:
        sentences.append(opening_idea)
    elif cls == "best" and best_san:
        phase_txt = f" σε αυτή τη φάση ({phase_el.lower()})" if phase_el else ""
        sentences.append(f"Η {san} είναι η κορυφαία επιλογή του Stockfish{phase_txt}.")
    elif diff > 25:
        sentences.append(f"Πολύ δυνατή επιλογή η {san}, η οποία βελτιώνει τη θέση σου κατά {_format_cp(diff)} και σου δίνει την πρωτοβουλία.")
    elif facts.get("gives_check"):
        sentences.append(f"Δυναμικό σαχ με την {san} που περιορίζει τις επιλογές του αντιπάλου και σε κρατάει σε θέση ισχύος.")
    elif facts.get("captured_piece_el"):
        sentences.append(f"Εύστοχη σύλληψη ({facts['captured_piece_el']}) με την {san} που διατηρεί τον έλεγχο της θέσης.")
    elif facts.get("is_promotion"):
        sentences.append(f"Η προαγωγή πιονιού με την {san} σφραγίζει αποφασιστικό υλικό πλεονέκτημα.")
    else:
        sentences.append(f"Η {san} είναι μια σταθερή και υγιής κίνηση ({_format_cp(diff)}).")

    if strat_notes and not opening_idea:
        sentences.append(" ".join(strat_notes[:2]))

    if best_line and len(best_line) >= 2 and not opening_idea:
        sentences.append(f"Η συνέχεια {' '.join(best_line[:4])} δείχνει το πιο συνεπές πλάνο για τις επόμενες κινήσεις.")

    # Integrate real PGN database commentary clearly marked with (from database)
    if odb.get("moves"):
        played_match = next((m for m in odb["moves"] if m["san"] == san), None)
        db_insight = _describe_db_context_el(
            played_match=played_match,
            odb=odb,
            eco=odb.get("eco") or "",
            opening=odb.get("opening") or "",
            move_num=move_num,
            existing_text=" ".join(sentences),
        )
        if db_insight:
            sentences.append(db_insight)

    return " ".join(sentences)


def _extract_usage(data: dict[str, Any]) -> dict[str, int]:
    meta = data.get("usageMetadata") or {}
    prompt_t = int(meta.get("promptTokenCount", 0) or 0)
    output_t = int(meta.get("candidatesTokenCount", 0) or 0)
    total_t = int(meta.get("totalTokenCount", prompt_t + output_t) or 0)
    return {"prompt_tokens": prompt_t, "output_tokens": output_t, "total_tokens": total_t}


def _sanitize_facts_for_llm(facts: dict[str, Any]) -> dict[str, Any]:
    """Strip noisy PGN bios/round results/markup before sending opening_db notes to Gemini."""
    odb = facts.get("opening_db")
    if not odb or not odb.get("moves"):
        return facts
    sanitized_moves = []
    for m in odb["moves"]:
        mc = dict(m)
        if mc.get("comment"):
            mc["comment"] = clean_pgn_comment(mc["comment"])
        sanitized_moves.append(mc)
    sanitized_facts = dict(facts)
    sanitized_facts["opening_db"] = {**odb, "moves": sanitized_moves}
    return sanitized_facts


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
    clean_facts = _sanitize_facts_for_llm(facts)
    prompt = (
        "Εξήγησε την παρακάτω σκακιστική κίνηση σε 1-2 σύντομες προτάσεις στα ελληνικά, "
        "βασιζόμενος αποκλειστικά στα facts:\n"
        f"{json.dumps(clean_facts, ensure_ascii=False)}"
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
