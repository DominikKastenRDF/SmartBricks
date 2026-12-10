import os
import io
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from ultralytics import YOLO

app = FastAPI(title="SmartBricks API", version="1.0.0")

# CORS aktivieren, damit Microsoft PowerApps / ngrok problemlos zugreifen können
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- 1. KI-Modell laden ---
MODEL_PATH = "models/smartbricks_v1/weights/best.pt"
# Fallback auf vortrainiertes Basismodell, solange euer eigenes Modell noch nicht trainiert wurde
model = YOLO(MODEL_PATH if os.path.exists(MODEL_PATH) else "yolo11n.pt")

# --- 2. Digitaler Regal-Zwilling & Live-Statistik (In-Memory) ---
MAX_FACH_KAPAZITAET = 50  # Maximale Steine pro Regalfach

regal_struktur = {
    "Stein_A": {"fach": "A1", "fuellstand": 0},
    "Stein_B": {"fach": "A2", "fuellstand": 0},
    "Stein_C": {"fach": "A3", "fuellstand": 0},
    "Stein_D": {"fach": "A4", "fuellstand": 0},
    "Stein_E": {"fach": "B1", "fuellstand": 0},
    "Stein_F": {"fach": "B2", "fuellstand": 0},
    "Stein_G": {"fach": "B3", "fuellstand": 0},
    "Stein_H": {"fach": "B4", "fuellstand": 0},
    "Stein_I": {"fach": "C1", "fuellstand": 0},
    "Stein_J": {"fach": "C2", "fuellstand": 0},
}

statistik = {
    "gesamt_erkannt": 0,
    "erfolgreich_einsortiert": 0,
    "ausschuss_beschaedigt": 0,
    "hinweis_zusammengesteckt": 0,
}

def weise_regalfach_zu(stein_klasse: str) -> dict:
    """Prüft Kapazität und weist bei vollem Fach automatisch ein neues Fach zu."""
    if stein_klasse not in regal_struktur:
        regal_struktur[stein_klasse] = {"fach": f"NEU_{len(regal_struktur)+1}", "fuellstand": 0}

    aktuelles_fach = regal_struktur[stein_klasse]
    
    # Kapazitätsprüfung laut Lastenheft (Punkt 4 & 7)
    if aktuelles_fach["fuellstand"] >= MAX_FACH_KAPAZITAET:
        neues_fach_name = f"{aktuelles_fach['fach']}_2"
        regal_struktur[stein_klasse] = {"fach": neues_fach_name, "fuellstand": 1}
        return {"fach": neues_fach_name, "hinweis": "Altes Fach voll! Neues Fach wurde allokiert."}
    
    aktuelles_fach["fuellstand"] += 1
    return {"fach": aktuelles_fach["fach"], "hinweis": "OK"}


# --- 3. API-Endpunkte ---

@app.get("/")
def health_check():
    return {
        "status": "online",
        "eigenes_modell_aktiv": os.path.exists(MODEL_PATH),
        "statistik": statistik
    }

@app.post("/analyze")
async def analyze_brick(file: UploadFile = File(...)):
    """Nimmt ein Kamerabild entgegen, klassifiziert den Stein und führt die Sortierlogik aus."""
    try:
        image_bytes = await file.read()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiges Bildformat.")

    # KI-Inferenz ausführen (Konfidenz-Schwellenwert z. B. 0.5)
    results = model.predict(image, conf=0.5, verbose=False)
    detections = results[0].boxes

    if len(detections) == 0:
        return {"status": "kein_stein_erkannt", "nachricht": "Bitte Stein mittig platzieren."}

    auswertungen = []

    for box in detections:
        cls_id = int(box.cls[0])
        konfidenz = round(float(box.conf[0]), 3)
        klassen_name = model.names[cls_id]
        statistik["gesamt_erkannt"] += 1

        # Sonderklasse 1: Zusammengesteckt
        if klassen_name == "Zusammengesteckt":
            statistik["hinweis_zusammengesteckt"] += 1
            auswertungen.append({
                "klasse": klassen_name,
                "konfidenz": konfidenz,
                "aktion": "TRENNEN",
                "nachricht": "Steine sind zusammengesteckt! Bitte zuerst trennen und erneut scannen."
            })

        # Sonderklasse 2: Beschädigt
        elif klassen_name == "Beschädigt":
            statistik["ausschuss_beschaedigt"] += 1
            auswertungen.append({
                "klasse": klassen_name,
                "konfidenz": konfidenz,
                "aktion": "AUSSCHUSS",
                "nachricht": "Beschädigter Stein erkannt! Bitte in den Ausschuss-Behälter aussortieren."
            })

        # Regulärer Standardstein
        else:
            statistik["erfolgreich_einsortiert"] += 1
            zuweisung = weise_regalfach_zu(klassen_name)
            auswertungen.append({
                "klasse": klassen_name,
                "konfidenz": konfidenz,
                "aktion": "EINSORTIEREN",
                "ziel_fach": zuweisung["fach"],
                "nachricht": f"In Fach {zuweisung['fach']} einsortieren ({zuweisung['hinweis']})."
            })

    return {
        "erkannte_objekte": len(auswertungen),
        "ergebnisse": auswertungen,
        "aktuelle_statistik": statistik
    }

@app.get("/regal")
def get_regal_status():
    """Gibt die aktuelle Belegung aller Regalfächer zurück."""
    return {"regal": regal_struktur, "statistik": statistik}