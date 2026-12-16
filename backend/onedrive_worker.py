import os
import sys
import time
from pathlib import Path
import msal
import requests
from dotenv import load_dotenv

# Pfade relativ zum Projektverzeichnis auflösen
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Konfiguration aus .env laden
CLIENT_ID = os.getenv("CLIENT_ID")
TENANT_ID = os.getenv("TENANT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
SITE_ID = os.getenv("SITE_ID")
DRIVE_ID = os.getenv("DRIVE_ID")

INPUT_FOLDER = os.getenv("INPUT_FOLDER", "SmartBricks/Input")
PROCESSED_FOLDER = os.getenv("OUTPUT_FOLDER", "SmartBricks/Processed")
API_PREDICT_URL = os.getenv("API_PREDICT_URL", "http://127.0.0.1:8000/predict")
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "5"))

# Schutz für fremde Rechner ohne .env (z. B. bei der Hochschulabgabe)
REQUIRED_VARS = {
    "CLIENT_ID": CLIENT_ID,
    "TENANT_ID": TENANT_ID,
    "CLIENT_SECRET": CLIENT_SECRET,
}
missing = [k for k, v in REQUIRED_VARS.items() if not v or v.startswith("deine-")]

if missing:
    print(f"[BRIDGE-HINWEIS] Keine gültigen Zugangsdaten in .env gefunden (fehlend: {', '.join(missing)}).")
    print("[BRIDGE-HINWEIS] OneDrive/SharePoint-Sync wird im lokalen Demo-Modus übersprungen.")
    print("[BRIDGE-HINWEIS] FastAPI & YOLOv11m sind unter http://127.0.0.1:8000/docs voll einsatzbereit.")
    sys.exit(0)

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPES = ["https://graph.microsoft.com/.default"]
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


def get_access_token() -> str:
    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        client_credential=CLIENT_SECRET,
    )
    result = app.acquire_token_for_client(scopes=SCOPES)
    if "access_token" not in result:
        raise RuntimeError(f"Azure-Authentifizierung fehlgeschlagen: {result.get('error_description', result)}")
    return result["access_token"]


def get_drive_base_url() -> str:
    if DRIVE_ID:
        return f"https://graph.microsoft.com/v1.0/drives/{DRIVE_ID}"
    if SITE_ID:
        return f"https://graph.microsoft.com/v1.0/sites/{SITE_ID}/drive"
    raise RuntimeError("Weder DRIVE_ID noch SITE_ID in der .env definiert.")


def list_input_images(headers: dict, drive_url: str) -> list:
    url = f"{drive_url}/root:/{INPUT_FOLDER}:/children"
    resp = requests.get(url, headers=headers, timeout=20)
    resp.raise_for_status()
    items = resp.json().get("value", [])
    return [
        item for item in items
        if "file" in item and item.get("name", "").lower().endswith(IMAGE_EXTENSIONS)
    ]


def download_file(headers: dict, drive_url: str, item_id: str) -> bytes:
    url = f"{drive_url}/items/{item_id}/content"
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.content


def ensure_folder_id(headers: dict, drive_url: str, folder_path: str) -> str:
    url = f"{drive_url}/root:/{folder_path}"
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    return resp.json()["id"]


def move_to_processed(headers: dict, drive_url: str, item_id: str, target_folder_id: str, filename: str):
    url = f"{drive_url}/items/{item_id}"
    payload = {
        "parentReference": {"id": target_folder_id},
        "name": filename,
    }
    resp = requests.patch(url, headers={**headers, "Content-Type": "application/json"}, json=payload, timeout=20)
    resp.raise_for_status()


def send_to_yolo_api(filename: str, image_bytes: bytes) -> dict:
    files = {"file": (filename, image_bytes, "image/jpeg")}
    resp = requests.post(API_PREDICT_URL, files=files, timeout=30)
    resp.raise_for_status()
    return resp.json()


def run_worker():
    drive_url = get_drive_base_url()
    print(f"[BRIDGE] Verbunden mit Graph API: {drive_url}")
    print(f"[BRIDGE] Überwache Ordner: '{INPUT_FOLDER}' (Intervall: {POLL_INTERVAL}s)")

    while True:
        try:
            token = get_access_token()
            headers = {"Authorization": f"Bearer {token}"}
            images = list_input_images(headers, drive_url)

            if images:
                target_folder_id = ensure_folder_id(headers, drive_url, PROCESSED_FOLDER)

            for item in images:
                item_id = item["id"]
                name = item["name"]
                print(f"[BRIDGE] Neues Bild erkannt: {name}")

                img_bytes = download_file(headers, drive_url, item_id)
                prediction = send_to_yolo_api(name, img_bytes)
                print(f"[BRIDGE] KI-Auswertung für {name} abgeschlossen: {prediction}")

                move_to_processed(headers, drive_url, item_id, target_folder_id, name)
                print(f"[BRIDGE] {name} nach '{PROCESSED_FOLDER}' verschoben.")

        except requests.exceptions.ConnectionError:
            print("[BRIDGE] Warte auf lokale FastAPI-Verbindung...")
        except Exception as exc:
            print(f"[BRIDGE-FEHLER] {exc}")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run_worker()