import os
import io
import base64
from pydantic import BaseModel
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from ultralytics import YOLO

app = FastAPI(title="SmartBricks API", version="1.1.0")

# CORS aktivieren, damit Microsoft PowerApps / Power Automate / ngrok problemlos zugreifen können
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- 1. KI-Modell laden ---
MODEL_PATH = "models/best.pt"
CONFIDENCE_THRESHOLD = 0.45  # Angepasst für Multi-Object-Detection mit V3-Background-Modell
model = YOLO(MODEL_PATH if os.path.exists(MODEL_PATH) else "yolo11n.pt")

# --- 2. Digitaler Regal-Zwilling & Live-Statistik (In-Memory) ---
MAX_FACH_KAPAZITAET = 50  # Maximale Steine pro Regalfach

# Feste Fachzuordnung für die 27 trainierten Klassen (9 Bauformen × 3 Farben)
# Regal A = Rot | Regal B = Gelb | Regal C = Blau
regal_struktur = {
    # Rot (Regal A)
    "1x1 rot": {"fach": "A1", "fuellstand": 0},
    "1x2 rot": {"fach": "A2", "fuellstand": 0},
    "1x3 rot": {"fach": "A3", "fuellstand": 0},
    "1x4 rot": {"fach": "A4", "fuellstand": 0},
    "2x2 rot": {"fach": "A5", "fuellstand": 0},
    "2x3 rot": {"fach": "A6", "fuellstand": 0},
    "2x4 rot": {"fach": "A7", "fuellstand": 0},
    "2x6 rot": {"fach": "A8", "fuellstand": 0},
    "2x8 rot": {"fach": "A9", "fuellstand": 0},
    # Gelb (Regal B)
    "1x1 gelb": {"fach": "B1", "fuellstand": 0},
    "1x2 gelb": {"fach": "B2", "fuellstand": 0},
    "1x3 gelb": {"fach": "B3", "fuellstand": 0},
    "1x4 gelb": {"fach": "B4", "fuellstand": 0},
    "2x2 gelb": {"fach": "B5", "fuellstand": 0},
    "2x3 gelb": {"fach": "B6", "fuellstand": 0},
    "2x4 gelb": {"fach": "B7", "fuellstand": 0},
    "2x6 gelb": {"fach": "B8", "fuellstand": 0},
    "2x8 gelb": {"fach": "B9", "fuellstand": 0},
    # Blau (Regal C)
    "1x1 blau": {"fach": "C1", "fuellstand": 0},
    "1x2 blau": {"fach": "C2", "fuellstand": 0},
    "1x3 blau": {"fach": "C3", "fuellstand": 0},
    "1x4 blau": {"fach": "C4", "fuellstand": 0},
    "2x2 blau": {"fach": "C5", "fuellstand": 0},
    "2x3 blau": {"fach": "C6", "fuellstand": 0},
    "2x4 blau": {"fach": "C7", "fuellstand": 0},
    "2x6 blau": {"fach": "C8", "fuellstand": 0},
    "2x8 blau": {"fach": "C9", "fuellstand": 0},
}

statistik = {
    "gesamt_erkannt": 0,
    "erfolgreich_einsortiert": 0,
    "ausschuss_beschaedigt": 0,
    "hinweis_zusammengesteckt": 0,
}


class Base64ImageRequest(BaseModel):
    image_base64: str
    filename: str | None = "powerapp_capture.jpg"


def weise_regalfach_zu(stein_klasse: str) -> dict:
    """Prüft Kapazität und weist bei vollem Fach automatisch ein Überlauffach zu."""
    if stein_klasse not in regal_struktur:
        regal_struktur[stein_klasse] = {
            "fach": f"NEU_{len(regal_struktur) + 1}",
            "fuellstand": 0,
        }

    aktuelles_fach = regal_struktur[stein_klasse]

    if aktuelles_fach["fuellstand"] >= MAX_FACH_KAPAZITAET:
        neues_fach_name = f"{aktuelles_fach['fach']}_2"
        regal_struktur[stein_klasse] = {"fach": neues_fach_name, "fuellstand": 1}
        return {
            "fach": neues_fach_name,
            "fuellstand": 1,
            "hinweis": "Altes Fach voll! Neues Fach wurde allokiert.",
        }

    aktuelles_fach["fuellstand"] += 1
    return {
        "fach": aktuelles_fach["fach"],
        "fuellstand": aktuelles_fach["fuellstand"],
        "hinweis": "OK",
    }


def verarbeite_bild(image: Image.Image) -> dict:
    """Führt die YOLOv11m-Inferenz bei imgsz=960 durch und wertet alle erkannten Steine aus."""
    results = model.predict(source=image, imgsz=960, conf=CONFIDENCE_THRESHOLD, verbose=False)
    result = results[0]

    erkannte_objekte = []

    # Sortierung nach Konfidenz absteigend, damit der sicherste Stein an Index 0 steht
    sortierte_boxen = sorted(result.boxes, key=lambda b: float(b.conf[0]), reverse=True)

    for idx, box in enumerate(sortierte_boxen, start=1):
        cls_id = int(box.cls[0])
        stein_klasse = model.names[cls_id]
        # Konfidenz direkt als Prozentzahl (z. B. 96.1 statt 0.961)
        konfidenz = round(float(box.conf[0]) * 100, 1)
        bbox = [round(float(coord), 1) for coord in box.xyxy[0].tolist()]
        statistik["gesamt_erkannt"] += 1

        # Sonderklassen-Logik (falls im Modell vorhanden)
        klasse_lower = stein_klasse.lower()
        if "beschaedigt" in klasse_lower or "beschädigt" in klasse_lower:
            statistik["ausschuss_beschaedigt"] += 1
            erkannte_objekte.append(
                {
                    "id": idx,
                    "klasse": stein_klasse,
                    "form": "-",
                    "farbe": "-",
                    "konfidenz": konfidenz,
                    "status": "AUSSCHUSS",
                    "regalfach": "AUSSCHUSS_BOX",
                    "fuellstand": 0,
                    "bbox": bbox,
                    "hinweis": "Beschädigter Stein erkannt – aussortiert.",
                }
            )
            continue

        if "zusammengesteckt" in klasse_lower:
            statistik["hinweis_zusammengesteckt"] += 1
            erkannte_objekte.append(
                {
                    "id": idx,
                    "klasse": stein_klasse,
                    "form": "-",
                    "farbe": "-",
                    "konfidenz": konfidenz,
                    "status": "MANUELLE_PRUEFUNG",
                    "regalfach": "TRENN_STATION",
                    "fuellstand": 0,
                    "bbox": bbox,
                    "hinweis": "Zusammengesteckte Steine erkannt – bitte manuell trennen.",
                }
            )
            continue

        # Reguläre Einsortierung ins Regal
        zuweisung = weise_regalfach_zu(stein_klasse)
        statistik["erfolgreich_einsortiert"] += 1

        # Form und Farbe für PowerApps sauber trennen (z. B. "2x4" und "blau")
        teile = stein_klasse.split(" ", 1)
        form = teile[0] if len(teile) > 0 else stein_klasse
        farbe = teile[1] if len(teile) > 1 else "unbekannt"

        erkannte_objekte.append(
            {
                "id": idx,
                "klasse": stein_klasse,
                "form": form,
                "farbe": farbe,
                "konfidenz": konfidenz,
                "status": "EINSORTIERT",
                "regalfach": zuweisung["fach"],
                "fuellstand": zuweisung["fuellstand"],
                "bbox": bbox,
                "hinweis": zuweisung["hinweis"],
            }
        )

    # Flache Hauptfelder (für Abwärtskompatibilität mit Einzelstein-Anzeige)
    haupt_ergebnis = erkannte_objekte[0] if erkannte_objekte else None

    # Aggregierte Multi-Brick-Felder für PowerApps-Labels & -Tabellen
    if erkannte_objekte:
        alle_klassen = ", ".join(obj["klasse"] for obj in erkannte_objekte)
        alle_formen = ", ".join(obj["form"] for obj in erkannte_objekte)
        alle_farben = ", ".join(obj["farbe"] for obj in erkannte_objekte)
        alle_regalfaecher = ", ".join(obj["regalfach"] for obj in erkannte_objekte)
        alle_konfidenzen = ", ".join(f"{obj['konfidenz']:.1f}".replace(".", ",") for obj in erkannte_objekte)
        eindeutige_regalfaecher = ", ".join(dict.fromkeys(obj["regalfach"] for obj in erkannte_objekte))
        zuordnung_text = " | ".join(
            f"{obj['klasse']} -> {obj['regalfach']} ({obj['konfidenz']:.1f}%)"
            for obj in erkannte_objekte
        )
    else:
        alle_klassen = "Kein Stein erkannt"
        alle_formen = "-"
        alle_farben = "-"
        alle_regalfaecher = "-"
        alle_konfidenzen = "0,0"
        eindeutige_regalfaecher = "-"
        zuordnung_text = "Keine Steine erkannt"

    return {
        "erfolg": len(erkannte_objekte) > 0,
        "anzahl_erkannt": len(erkannte_objekte),
        # Einzel-Hauptfelder (erster/stärkster Stein)
        "haupt_klasse": haupt_ergebnis["klasse"] if haupt_ergebnis else "Kein Stein erkannt",
        "haupt_form": haupt_ergebnis["form"] if haupt_ergebnis else "-",
        "haupt_farbe": haupt_ergebnis["farbe"] if haupt_ergebnis else "-",
        "haupt_regalfach": haupt_ergebnis["regalfach"] if haupt_ergebnis else "-",
        "haupt_konfidenz": haupt_ergebnis["konfidenz"] if haupt_ergebnis else 0.0,
        "haupt_status": haupt_ergebnis["status"] if haupt_ergebnis else "NICHTS_ERKANNT",
        # Neue Multi-Brick-Summenfelder (für mehrere Steine gleichzeitig)
        "alle_klassen": alle_klassen,
        "alle_formen": alle_formen,
        "alle_farben": alle_farben,
        "alle_regalfaecher": alle_regalfaecher,
        "alle_konfidenzen": alle_konfidenzen,
        "eindeutige_regalfaecher": eindeutige_regalfaecher,
        "zuordnung_text": zuordnung_text,
        # Vollständige Liste aller erkannten Steine (ideal für PowerApps Gallery)
        "objekte": erkannte_objekte,
        "statistik": statistik,
    }


# --- 3. API-Endpunkte ---

@app.get("/")
def health_check():
    return {
        "status": "online",
        "eigenes_modell_aktiv": os.path.exists(MODEL_PATH),
        "modell_pfad": MODEL_PATH,
        "confidence_threshold": CONFIDENCE_THRESHOLD,
        "statistik": statistik,
    }


@app.post("/analyze")
async def analyze_brick(file: UploadFile = File(...)):
    """Klassischer Multipart-Upload (ideal für Swagger-Tests oder HTTP-File-Upload)."""
    try:
        contents = await file.read()
        image = Image.open(io.BytesIO(contents)).convert("RGB")
        return verarbeite_bild(image)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Bild konnte nicht verarbeitet werden: {exc}")


@app.post("/analyze-base64")
async def analyze_brick_base64(payload: Base64ImageRequest):
    """Base64-JSON-Endpunkt (ideal für Microsoft PowerApps Camera-Control & Power Automate)."""
    try:
        b64_data = payload.image_base64
        # Entfernt optionales Data-URI-Präfix wie "data:image/jpeg;base64,"
        if "," in b64_data:
            b64_data = b64_data.split(",", 1)[1]

        image_bytes = base64.b64decode(b64_data)
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return verarbeite_bild(image)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Base64-Bild ungültig: {exc}")


@app.get("/regal")
def get_regal_uebersicht():
    """Liefert den aktuellen Füllstand aller Regalfächer für die PowerApps-Bestandsansicht."""
    faecher_liste = [
        {
            "klasse": klasse,
            "fach": daten["fach"],
            "fuellstand": daten["fuellstand"],
            "max_kapazitaet": MAX_FACH_KAPAZITAET,
        }
        for klasse, daten in regal_struktur.items()
    ]
    return {
        "max_kapazitaet": MAX_FACH_KAPAZITAET,
        "faecher": faecher_liste,
        "statistik": statistik,
    }


@app.post("/reset")
def reset_system():
    """Setzt alle Regalfüllstände und Zähler für eine neue Demo zurück."""
    for klasse in regal_struktur:
        regal_struktur[klasse]["fuellstand"] = 0
        # Überlauf-Suffixe (_2) bei Reset wieder auf Basis-Fach zurücksetzen
        if regal_struktur[klasse]["fach"].endswith("_2"):
            regal_struktur[klasse]["fach"] = regal_struktur[klasse]["fach"][:-2]

    for key in statistik:
        statistik[key] = 0

    return {"status": "zurueckgesetzt", "statistik": statistik}