import os
import json
import time
import shutil
from PIL import Image
from ultralytics import YOLO

# --- 1. PFAD ZUM LOKALEN ONEDRIVE-ORDNER ANPASSEN ---
BRIDGE_DIR = r"C:\Users\Domin\Rudolf-Diesel-Fachschule - Nürnberg\SmartBricks_Bridge"

INBOX_DIR = os.path.join(BRIDGE_DIR, "inbox")
OUTBOX_DIR = os.path.join(BRIDGE_DIR, "outbox")
PROCESSED_DIR = os.path.join(BRIDGE_DIR, "processed")

for folder in [INBOX_DIR, OUTBOX_DIR, PROCESSED_DIR]:
    os.makedirs(folder, exist_ok=True)

# --- 2. KI-Modell & Regal-Logik laden ---
MODEL_PATH = "models/smartbricks_v1/weights/best.pt"
model = YOLO(MODEL_PATH if os.path.exists(MODEL_PATH) else "yolo11n.pt")

MAX_FACH_KAPAZITAET = 50
regal_struktur = {
    f"Stein_{c}": {"fach": f"{row}{col}", "fuellstand": 0}
    for c, (row, col) in zip(
        "ABCDEFGHIJ",
        [("A",1),("A",2),("A",3),("A",4),("B",1),("B",2),("B",3),("B",4),("C",1),("C",2)]
    )
}

def weise_regalfach_zu(stein_klasse: str) -> str:
    if stein_klasse not in regal_struktur:
        regal_struktur[stein_klasse] = {"fach": f"NEU_{len(regal_struktur)+1}", "fuellstand": 0}
    fach_info = regal_struktur[stein_klasse]
    if fach_info["fuellstand"] >= MAX_FACH_KAPAZITAET:
        neues_fach = f"{fach_info['fach']}_2"
        regal_struktur[stein_klasse] = {"fach": neues_fach, "fuellstand": 1}
        return neues_fach
    fach_info["fuellstand"] += 1
    return fach_info["fach"]

# --- 3. Überwachungs-Loop für den OneDrive-Ordner ---
def run_bridge_worker():
    print(f"Überwache OneDrive-Inbox: {INBOX_DIR}")
    print("Warte auf neue Bilder aus SharePoint / Power Automate...")

    while True:
        try:
            for filename in os.listdir(INBOX_DIR):
                if not filename.lower().endswith(('.png', '.jpg', '.jpeg')):
                    continue

                img_path = os.path.join(INBOX_DIR, filename)
                item_id, _ = os.path.splitext(filename)  # Dateiname = SharePoint Element-ID

                # Kurz warten, bis OneDrive die Datei vollständig heruntergeladen hat
                time.sleep(0.5)
                try:
                    image = Image.open(img_path).convert("RGB")
                except Exception:
                    continue  # Datei wird gerade noch von OneDrive geschrieben

                print(f"\n[SharePoint ID {item_id}] Bild erkannt – starte KI-Analyse...")
                results = model.predict(image, conf=0.5, verbose=False)
                detections = results[0].boxes

                if len(detections) == 0:
                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": "Kein Stein erkannt",
                        "ZugewiesenerRegalplatz": "-",
                        "KiKonfidenz": 0.0
                    }
                else:
                    best_box = max(detections, key=lambda b: float(b.conf[0]))
                    klasse = model.names[int(best_box.cls[0])]
                    konfidenz = round(float(best_box.conf[0]), 3)

                    if klasse == "Zusammengesteckt":
                        regalplatz = "TRENNEN (Manuell)"
                    elif klasse == "Beschädigt":
                        regalplatz = "AUSSCHUSS"
                    else:
                        regalplatz = weise_regalfach_zu(klasse)

                    result_data = {
                        "ItemID": item_id,
                        "ErkannterStein": klasse,
                        "ZugewiesenerRegalplatz": regalplatz,
                        "KiKonfidenz": konfidenz
                    }

                # Ergebnis als JSON in die Outbox schreiben (für Power Automate Flow 2)
                out_json_path = os.path.join(OUTBOX_DIR, f"{item_id}.json")
                with open(out_json_path, "w", encoding="utf-8") as f:
                    json.dump(result_data, f, ensure_ascii=False)

                # Verarbeitetes Bild ins Archiv verschieben
                shutil.move(img_path, os.path.join(PROCESSED_DIR, filename))
                print(f"[SharePoint ID {item_id}] Fertig -> {result_data}")

        except Exception as e:
            print(f"Fehler im Bridge-Worker: {e}")

        time.sleep(1)

if __name__ == "__main__":
    run_bridge_worker()