# ☁️ Οδηγός Φιλοξενίας σε Oracle Cloud Free Tier (24/7 + HTTPS + Stockfish 19)

Αυτός ο οδηγός ανεβάζει το **ChessCoach AI** σε ένα **Always Free Oracle Cloud VM** (€0/μήνα, 24/7, μόνιμος δίσκος για `user_profiles/`, Stockfish + Caddy HTTPS + προαιρετικό 24/7 `bot_worker.py`).

---

## Βήμα 1: Δημιουργία Always Free VM στο Oracle Cloud
1. Κάνε εγγραφή στο **Oracle Cloud Free Tier**.
2. Πήγαινε **Compute → Instances → Create Instance**:
   * **Image:** Ubuntu 24.04 (ή 22.04) LTS
   * **Shape (Προτεινόμενο):** `VM.Standard.A1.Flex` (**Ampere ARM64**, Always Free έως 4 OCPU / 24GB RAM — ξεκίνα με **2 OCPU / 12GB RAM**).
     *(Εναλλακτικά `VM.Standard.E2.1.Micro` AMD x86_64 Always Free — 1GB RAM, επίσης υποστηρίζεται.)*
   * Κατέβασε το **SSH private key** σου.
   * Σημείωσε τη **Public IP** του VM.

## Βήμα 2: Άνοιγμα θυρών 80 & 443 στο Oracle Cloud
Στο Oracle Console: **VCN → Security Lists → Default Security List → Add Ingress Rules**:
* Source CIDR: `0.0.0.0/0`, Protocol: `TCP`, Destination Port: **`80`**
* Source CIDR: `0.0.0.0/0`, Protocol: `TCP`, Destination Port: **`443`**

*(Χρειάζεται και αυτό εκτός από το `ufw` μέσα στο VM!)*

## Βήμα 3: Δωρεάν domain για HTTPS (Let's Encrypt / Play Store)
Το Play Store και το `Login with Lichess` σε παραγωγή θέλουν **HTTPS**.
* Φτιάξε ένα δωρεάν domain π.χ. στο **DuckDNS** (`mychesscoach.duckdns.org`) και δώσε του τη **Public IP** του Oracle VM (ή χρησιμοποίησε δικό σου domain με `A` record).

## Βήμα 4: Ανέβασμα κώδικα & αυτόματη εγκατάσταση
Συνδέσου με SSH στο VM:
```bash
ssh -i /path/to/key.key ubuntu@YOUR_PUBLIC_IP
```

Κάνε clone το repo σου (ή αντίγραψε τα αρχεία με `scp`/`rsync`) και τρέξε το έτοιμο script:
```bash
git clone https://github.com/YOUR_USER/mychessapp.git
cd mychessapp
sudo APP_DOMAIN="mychesscoach.duckdns.org" bash deploy/oracle/setup_oracle.sh
```

Το script:
* Εγκαθιστά Python venv, **`requirements.txt` (χωρίς `torch`)**, **Stockfish** και **Caddy**.
* Φτιάχνει `/opt/mychessapp/user_profiles/` (μόνιμη αποθήκευση!).
* Δημιουργεί `.env` με ασφαλές τυχαίο `FLASK_SECRET_KEY`.
* Ξεκινά `chess-coach-web.service` (gunicorn + Stockfish) και **Caddy HTTPS** (με zero-buffer SSE proxy!).

## Βήμα 5: Ρύθμιση `.env` & προαιρετικό 24/7 Bot Worker
```bash
sudo nano /opt/mychessapp/.env
```
Έλεγξε/συμπλήρωσε:
* `LICHESS_REDIRECT_URI=https://mychesscoach.duckdns.org/auth/callback`
* `GEMINI_API_KEY=...` *(προαιρετικό — χωρίς αυτό λειτουργεί το δωρεάν Greek rule-based)*
* `LICHESS_BOT_TOKEN=lip_...` *(προαιρετικό — για 24/7 bot στο Lichess)*
* `ANDROID_PACKAGE_NAME=gr.mychesscoach.twa` *(για Play Store TWA)*
* `ANDROID_SHA256_FINGERPRINT=...` *(από το Bubblewrap / Play Console)*

Επανεκκίνηση:
```bash
sudo systemctl restart chess-coach-web
# Αν έβαλες LICHESS_BOT_TOKEN:
sudo systemctl enable --now chess-coach-bot
```

## Βήμα 6: Έλεγχος
```bash
curl https://mychesscoach.duckdns.org/api/health
curl https://mychesscoach.duckdns.org/manifest.json || curl https://mychesscoach.duckdns.org/static/manifest.json
```
Επιβεβαίωσε `"stockfish_available": true` και άνοιξε `https://mychesscoach.duckdns.org/privacy`.
