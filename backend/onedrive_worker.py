import os
import json
import time
import shutil
import urllib.request
import urllib.error
import uuid

# --- 1. PFAD ZUM LOKALEN ONEDRIVE-ORDNER ---
BRIDGE_DIR = r"C:\Users\Domin\Rudolf-Diesel-Fachschule - NÃ¼rnberg\WIV_2527_KiKon - Kasten_SmartBricks"

INBOX_DIR = os.path.join(BRIDGE_DIR, "inbox")
OUTBOX_DIR = os.path.join(BRIDGE_DIR, "outbox")
PROCESSED_DIR = os.path.join(BRIDGE_DIR, "processed")

API_URL = "http://127.0.0.1:8000/analyze"

for folder in [INBOX_DIR, OUTBOX_DIR, PROCESSED_DIR]:
    os.makedirs(folder, exist_ok=True)


def warte_auf_datei_freigabe(dateipfad: str, timeout: float = 10.0) -> bool:
    """Wartet, bis OneDrive die Bilddatei vollstÃ¤ndig heruntergeladen hat."""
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


# --- 2. Ãœberwachungs-Loop fÃ¼r den OneDrive-Ordner ---
def run_bridge_worker():
    print(f"Ãœberwache OneDrive-Inbox: {INBOX_DIR}")
    print(f"Verbinde mit lokalem KI-Server: {API_URL}")
    print("Warte auf neue Bilder aus SharePoint / Power Automate...")

    while True:
        try:
            for filename in os.listdir(INBOX_DIR):
                if not filename.lower().endswith((".png", ".jpg", ".jpeg")):
                    continue

                img_path = os.path.join(INBOX_DIR, filename)
                item_id, _ = os.path.splitext(filename)  # Dateiname = SharePoint Element-ID

                if not warte_auf_datei_freigabe(img_path):
                    continue  # Datei wird gerade noch von OneDrive geschrieben

                print(f"\n[SharePoint ID {item_id}] Bild erkannt â€“ sende an KI-Server...")
                api_res = sende_an_fastapi(img_path)

                # Exaktes JSON-Schema fÃ¼r Power Automate Flow 2 ("OneDrive zu SharePoint")
                anzahl = api_res.get("anzahl_erkannt", 0)
                if anzahl == 0 or not api_res.get("erfolg"):
                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": "Kein Stein erkannt",
                        "ZugewiesenerRegalplatz": "-",
                        "KiKonfidenz": 0.0,
                    }
                else:
                    # Fallback auf haupt_klasse/haupt_regalfach, falls noch eine Ã¤ltere main.py lÃ¤uft
                    alle_steine = api_res.get("alle_klassen") or api_res.get("haupt_klasse", "-")
                    alle_faecher = api_res.get("alle_regalfaecher") or api_res.get("haupt_regalfach", "-")

                    # Konfidenz als Prozentwert (z. B. 96.1) Ã¼bernehmen
                    konfidenz_wert = float(api_res.get("haupt_konfidenz", 0.0))
                    if 0.0 < konfidenz_wert <= 1.0:
                        konfidenz_wert = round(konfidenz_wert * 100, 1)

                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": alle_steine,
                        "ZugewiesenerRegalplatz": alle_faecher,
                        "KiKonfidenz": konfidenz_wert,
                    }

                # Ergebnis als {item_id}.json in die Outbox schreiben
                out_json_path = os.path.join(OUTBOX_DIR, f"{item_id}.json")
                with open(out_json_path, "w", encoding="utf-8") as f:
                    json.dump(result_data, f, ensure_ascii=False)

                # Verarbeitetes Bild ins Archiv verschieben
                archiv_path = os.path.join(PROCESSED_DIR, filename)
                if os.path.exists(archiv_path):
                    os.remove(archiv_path)
                shutil.move(img_path, archiv_path)
                print(f"[SharePoint ID {item_id}] Fertig ({anzahl} Stein(e)) -> {result_data}")

        except urllib.error.URLError as e:
            print(f"[FEHLER] KI-Server unter {API_URL} nicht erreichbar: {e}")
        except Exception as e:
            print(f"Fehler im Bridge-Worker: {e}")

        time.sleep(1)


if __name__ == "__main__":
    run_bridge_worker()
