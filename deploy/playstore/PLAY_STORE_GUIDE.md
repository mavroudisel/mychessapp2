# 📱 Οδηγός Δημοσίευσης στο Google Play Store (PWA + TWA)

Αφού το **ChessCoach AI** τρέχει ζωντανά με HTTPS στο Oracle Cloud (`https://YOUR_DOMAIN`), η μετατροπή σε πραγματικό Android app (`.aab`) για το **Google Play Store** γίνεται σε λίγα λεπτά.

---

## Επιλογή Α: PWABuilder (πιο εύκολο — χωρίς Android Studio!)
1. Πήγαινε στο [pwabuilder.com](https://www.pwabuilder.com).
2. Επικόλλησε το live URL σου: `https://YOUR_DOMAIN`.
3. Το PWABuilder θα διαβάσει αυτόματα το `/static/manifest.json`, το `/sw.js` και τα εικονίδια `192×192` / `512×512`.
4. Πάτησε **Package for Stores → Android → Generate Package**.
5. Κατέβασε το `.zip` που περιέχει το **`.aab` (Android App Bundle)** και το signing key (`signing.keystore`).

## Επιλογή Β: Bubblewrap CLI (επίσημο εργαλείο Google)
```bash
npm install -g @bubblewrap/cli
bubblewrap init --manifest=https://YOUR_DOMAIN/static/manifest.json
bubblewrap build
```
Παράγει το υπογεγραμμένο `app-release-bundle.aab` + `assetlinks.json`.

---

## Digital Asset Links (για Full-Screen χωρίς browser bar)
Σημείωσε το **SHA-256 fingerprint** του signing key σου (ή από το **Play Console → Setup → App integrity → App signing key certificate**) και πρόσθεσέ το στο `/opt/mychessapp/.env`:

```env
ANDROID_PACKAGE_NAME=gr.mychesscoach.twa
ANDROID_SHA256_FINGERPRINT=AA:BB:CC:...
```
Κάνε restart: `sudo systemctl restart chess-coach-web`.
Επαλήθευσε: `https://YOUR_DOMAIN/.well-known/assetlinks.json`.

## Google Play Console Checklist
* [ ] Ενεργός λογαριασμός Google Play Console (\$25 εφάπαξ).
* [ ] Ανέβασμα `app-release-bundle.aab` σε **Internal / Closed Testing** (για νέους προσωπικούς λογαριασμούς: **12 testers × 14 συνεχόμενες ημέρες**).
* [ ] **Privacy Policy URL:** `https://YOUR_DOMAIN/privacy`.
* [ ] **App Icon:** `static/icons/icon-512.png`.
* [ ] **Feature Graphic:** `1024×500` + screenshots από desktop/κινητό.
* [ ] **Content Rating & Data Safety form** (δήλωσε χρήση Lichess username / session cookie, καμία πώληση δεδομένων).
