import os
import sys
import json
import time
import shutil
import urllib.request
import urllib.error
import uuid
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# --- 1. PFAD ZUM LOKALEN ONEDRIVE-ORDNER ---
DEFAULT_BRIDGE_DIR = r"C:\Users\Domin\Rudolf-Diesel-Fachschule - Nürnberg\WIV_2527_KiKon - Kasten_SmartBricks"
BRIDGE_DIR = os.getenv("BRIDGE_DIR", DEFAULT_BRIDGE_DIR)

if not BRIDGE_DIR or not os.path.exists(BRIDGE_DIR):
    print(f"[BRIDGE-HINWEIS] Lokaler OneDrive-Sync-Ordner nicht gefunden: {BRIDGE_DIR}", flush=True)
    print("[BRIDGE-HINWEIS] Bridge wird im lokalen Demo-Modus übersprungen (Pfad in .env über BRIDGE_DIR anpassbar).", flush=True)
    print("[BRIDGE-HINWEIS] FastAPI & YOLOv11m sind unter http://127.0.0.1:8000/docs voll einsatzbereit.", flush=True)
    sys.exit(0)

INBOX_DIR = os.path.join(BRIDGE_DIR, "inbox")
OUTBOX_DIR = os.path.join(BRIDGE_DIR, "outbox")
PROCESSED_DIR = os.path.join(BRIDGE_DIR, "processed")

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000/analyze")

for folder in [INBOX_DIR, OUTBOX_DIR, PROCESSED_DIR]:
    os.makedirs(folder, exist_ok=True)


def warte_auf_datei_freigabe(dateipfad: str, timeout: float = 10.0) -> bool:
    """Wartet, bis OneDrive die Bilddatei vollständig heruntergeladen hat."""
    start = time.time()
    letzte_groesse = -1

    while time.time() - start < timeout:
        try:
            aktuelle_groesse = os.path.getsize(dateipfad)
            if aktuelle_groesse > 0 and aktuelle_groesse == letzte_groesse:
                with open(dateipfad, "rb"):
                    return True
            letzte_groesse = aktuelle_groesse
        except (OSError, PermissionError):
            pass
        time.sleep(0.4)
    return False


def sende_an_fastapi(dateipfad: str) -> dict:
    """Sendet das Bild an den laufenden SmartBricks FastAPI-Server."""
    boundary = f"----SmartBricksBoundary{uuid.uuid4().hex}"
    dateiname = os.path.basename(dateipfad)

    with open(dateipfad, "rb") as f:
        bild_daten = f.read()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{dateiname}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + bild_daten + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        API_URL,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


# --- 2. Überwachungs-Loop für den OneDrive-Ordner ---
def run_bridge_worker():
    print(f"Überwache OneDrive-Inbox: {INBOX_DIR}", flush=True)
    print(f"Verbinde mit lokalem KI-Server: {API_URL}", flush=True)
    print("Warte auf neue Bilder aus SharePoint / Power Automate...", flush=True)

    while True:
        try:
            for filename in os.listdir(INBOX_DIR):
                if filename.startswith(".") or filename.lower() == "desktop.ini":
                    continue
                if not filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
                    print(f"[HINWEIS] Datei in Inbox ignoriert (unbekanntes Format): {filename}", flush=True)
                    continue

                img_path = os.path.join(INBOX_DIR, filename)
                item_id, _ = os.path.splitext(filename)

                if not warte_auf_datei_freigabe(img_path):
                    continue

                print(f"\n[SharePoint ID {item_id}] Bild erkannt – sende an KI-Server...", flush=True)
                api_res = sende_an_fastapi(img_path)

                anzahl = api_res.get("anzahl_erkannt", 0)
                if anzahl == 0 or not api_res.get("erfolg"):
                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": "Kein Stein erkannt",
                        "ZugewiesenerRegalplatz": "-",
                        "KiKonfidenz": 0.0,
                    }
                else:
                    alle_steine = api_res.get("alle_klassen") or api_res.get("haupt_klasse", "-")
                    alle_faecher = api_res.get("alle_regalfaecher") or api_res.get("haupt_regalfach", "-")

                    konfidenz_wert = float(api_res.get("haupt_konfidenz", 0.0))
                    if 0.0 < konfidenz_wert <= 1.0:
                        konfidenz_wert = round(konfidenz_wert * 100, 1)

                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": alle_steine,
                        "ZugewiesenerRegalplatz": alle_faecher,
                        "KiKonfidenz": konfidenz_wert,
                    }

                out_json_path = os.path.join(OUTBOX_DIR, f"{item_id}.json")
                with open(out_json_path, "w", encoding="utf-8") as f:
                    json.dump(result_data, f, ensure_ascii=False)

                archiv_path = os.path.join(PROCESSED_DIR, filename)
                if os.path.exists(archiv_path):
                    os.remove(archiv_path)
                shutil.move(img_path, archiv_path)
                print(f"[SharePoint ID {item_id}] Fertig ({anzahl} Stein(e)) -> {result_data}", flush=True)

        except urllib.error.URLError as e:
            print(f"[FEHLER] KI-Server unter {API_URL} nicht erreichbar: {e}", flush=True)
        except Exception as e:
            print(f"Fehler im Bridge-Worker: {e}", flush=True)

        time.sleep(1)


if __name__ == "__main__":
    run_bridge_worker()
