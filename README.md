# ♟️ Cloud AI Chess Coach & Personalized Bot

Πλήρης υλοποίηση της προδιαγραφής [gemini-code-1798806574075.md](gemini-code-1798806574075.md):
1. **Εξατομικευμένο Lichess Bot (ONNX Runtime, χωρίς `torch` στο production)** με Stockfish Blunder Safety Guard (~250 cp).
2. **Σύγχρονη Web Εφαρμογή (Next-Gen Take Take Take style)** με **Lichess OAuth2 PKCE**, **Human Pairing**, **Post-Game Recap Feed**, **3-Tier AI Coach στα ελληνικά** και **Fair Play by Design**.

---

## Δομή Αρχείων

```text
mychessapp/
├── training/                       # Τρέχει ΜΟΝΟ τοπικά ή σε Google Colab
│   ├── train_clone_bot.py          # Λήψη/ανάγνωση PGN -> εκπαίδευση PyTorch CNN
│   ├── export_to_onnx.py           # Εξαγωγή σε my_chess_bot.onnx (+ .data) & vocab.npz
│   └── training_requirements.txt   # torch, python-chess, numpy, requests, onnx, onnxruntime
├── bot_worker.py                   # Background Lichess bot (casual auto-accept + ONNX + SF guard)
├── lichess_auth.py                 # OAuth2 PKCE helpers (board:play challenge:write)
├── tactical_detector.py            # python-chess tactical facts extractor
├── coach_llm.py                    # Gemini Flash narrator + Greek rule-based fallback
├── hybrid_coach_app.py             # Flask server + API routes + Fair Play gate
├── templates/index.html            # Modern accessible UI (light/dark, native <dialog>)
├── static/styles.css               # Responsive CSS Grid/Container Queries & light-dark() tokens
├── static/app.js                   # Interactive board, SVG arrows, Recap Feed & Review
├── tests/test_core.py              # Unit & Fair Play API tests
├── requirements.txt                # Production deps (ΧΩΡΙΣ torch!)
├── render_build.sh                 # Install deps + download Stockfish binary
└── .env.example                    # Πρότυπο environment variables
```

---

## Γρήγορη Εκκίνηση (Τοπικά)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python3 hybrid_coach_app.py
```

Άνοιξε το `http://localhost:5000`.
> **Σημείωση:** Η εφαρμογή λειτουργεί άμεσα και **χωρίς** API keys, εκπαιδευμένο ONNX μοντέλο ή Stockfish binary (ενεργοποιείται αυτόματα demo Recap Feed, τοπικό bot sandbox, fallback evaluator και rule-based ελληνικός σχολιασμός).

---

## 1. Εκπαίδευση & Εξαγωγή ONNX (Τοπικά ή Google Colab)

```bash
pip install -r training/training_requirements.txt

# Από Lichess API:
python training/train_clone_bot.py --username YOUR_LICHESS_USER --max-games 300 --epochs 12

# Ή από τοπικό PGN αρχείο:
python training/train_clone_bot.py --pgn games.pgn --username YOUR_LICHESS_USER --epochs 15

# Εξαγωγή σε ONNX + έλεγχος με onnxruntime:
python training/export_to_onnx.py \
  --checkpoint training/artifacts/clone_model.pt \
  --output my_chess_bot.onnx \
  --vocab vocab.npz
```

Κάνε commit τα `my_chess_bot.onnx` (και `my_chess_bot.onnx.data` αν δημιουργηθεί) + `vocab.npz` στο repository για production.

---

## 2. Εκκίνηση Lichess Bot Worker

```bash
export LICHESS_BOT_TOKEN="lip_xxxxxxxxxxxx"
export BOT_USERNAME="vas_ai_bot1"
python3 bot_worker.py
```

* Αποδέχεται αυτόματα **casual standard** προκλήσεις (απορρίπτει rated/variants).
* Παίζει την κορυφαία νόμιμη πρόβλεψη του ONNX μοντέλου και ενεργοποιεί **Stockfish Safety Guard** αν η απώλεια ξεπερνά τα `BLUNDER_THRESHOLD_CP` (default `250`).

---

## 3. Deploy στο Render (Free 512MB RAM)

* **Build Command:** `chmod +x render_build.sh && ./render_build.sh`
* **Start Command:** `gunicorn hybrid_coach_app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`
* **Environment Variables:** `FLASK_SECRET_KEY`, `FLASK_ENV=production`, `BOT_USERNAME`, `LICHESS_CLIENT_ID`, `LICHESS_REDIRECT_URI`, `GEMINI_API_KEY` (προαιρετικό).

---

## 4. Έλεγχος / Tests

```bash
python3 -m unittest discover -s tests -v
```
