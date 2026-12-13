import os
import io
import json
import time
import msal
import requests
from PIL import Image
from dotenv import load_dotenv
from ultralytics import YOLO

load_dotenv()

HOSTNAME = os.getenv("SHAREPOINT_HOSTNAME")
SITE_PATH = os.getenv("SITE_PATH")
LIST_NAME = os.getenv("LIST_NAME", "Kasten_SmartBricks_Data")
CLIENT_ID = os.getenv("CLIENT_ID", "14d82eec-204b-4c2f-b7e8-296a70dab67e")
TENANT_ID = os.getenv("TENANT_ID", "common")

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPES = ["Sites.ReadWrite.All"]
TOKEN_CACHE_FILE = ".token_cache.bin"

# --- KI-Modell & Regal-Logik laden ---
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

# --- Microsoft Graph Authentifizierung (mit lokalem Token-Cache) ---
def get_access_token():
    cache = msal.SerializableTokenCache()
    if os.path.exists(TOKEN_CACHE_FILE):
        cache.deserialize(open(TOKEN_CACHE_FILE, "r").read())

    app = msal.PublicClientApplication(CLIENT_ID, authority=AUTHORITY, token_cache=cache)
    accounts = app.get_accounts()
    result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None

    if not result:
        flow = app.initiate_device_flow(scopes=SCOPES)
        print("\n" + "="*60)
        print("EINMALIGER SHAREPOINT-LOGIN ERFORDERLICH:")
        print(flow["message"])
        print("="*60 + "\n")
        result = app.acquire_token_by_device_flow(flow)

    if cache.has_state_changed:
        with open(TOKEN_CACHE_FILE, "w") as f:
            f.write(cache.serialize())

    if "access_token" not in result:
        raise RuntimeError(f"Login fehlgeschlagen: {result.get('error_description')}")
    return result["access_token"]

def get_site_and_list_ids(headers):
    site_url = f"https://graph.microsoft.com/v1.0/sites/{HOSTNAME}:{SITE_PATH}"
    site_res = requests.get(site_url, headers=headers).json()
    site_id = site_res["id"]

    lists_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/lists"
    lists_res = requests.get(lists_url, headers=headers).json()
    for lst in lists_res.get("value", []):
        if lst["name"] == LIST_NAME or lst["displayName"] == LIST_NAME:
            return site_id, lst["id"]
    raise ValueError(f"Liste '{LIST_NAME}' nicht gefunden!")

def download_sharepoint_image(site_id, bild_feld, headers):
    """Lädt das Bild aus einer SharePoint-Bildspalte (Image Column) herunter."""
    if isinstance(bild_feld, str):
        bild_feld = json.loads(bild_feld)
    
    server_rel_url = bild_feld.get("serverRelativeUrl")
    file_name = bild_feld.get("fileName")

    drives_res = requests.get(f"https://graph.microsoft.com/v1.0/sites/{site_id}/drives", headers=headers).json()
    for drive in drives_res.get("value", []):
        if "SiteAssets" in drive.get("webUrl", "") or drive.get("name") == "Site Assets":
            rel_path = server_rel_url.split("SiteAssets/")[-1] if server_rel_url and "SiteAssets/" in server_rel_url else f"Lists/{file_name}"
            file_url = f"https://graph.microsoft.com/v1.0/drives/{drive['id']}/root:/{rel_path}:/content"
            img_resp = requests.get(file_url, headers=headers)
            if img_resp.status_code == 200:
                return Image.open(io.BytesIO(img_resp.content)).convert("RGB")
    return None

def run_worker():
    token = get_access_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    site_id, list_id = get_site_and_list_ids(headers)
    print(f"Verbunden mit SharePoint-Liste '{LIST_NAME}'. Warte auf neue Bilder aus PowerApps...")

    while True:
        try:
            token = get_access_token()
            headers["Authorization"] = f"Bearer {token}"

            items_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/lists/{list_id}/items?expand=fields"
            items = requests.get(items_url, headers=headers).json().get("value", [])

            for item in items:
                fields = item.get("fields", {})
                item_id = item["id"]
                titel = fields.get("Title", item_id)

                # Nur Zeilen verarbeiten, die ein Bild haben und noch nicht ausgewertet wurden
                if fields.get("Bild") and not fields.get("ErkannterStein"):
                    print(f"\n[Scan #{titel}] Neues Bild gefunden – starte KI-Analyse...")
                    image = download_sharepoint_image(site_id, fields["Bild"], headers)

                    if image is None:
                        print(f"[Scan #{titel}] Fehler beim Bild-Download.")
                        continue

                    results = model.predict(image, conf=0.5, verbose=False)
                    detections = results[0].boxes

                    if len(detections) == 0:
                        update_data = {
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

                        update_data = {
                            "ErkannterStein": klasse,
                            "ZugewiesenerRegalplatz": regalplatz,
                            "KiKonfidenz": konfidenz
                        }

                    patch_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/lists/{list_id}/items/{item_id}/fields"
                    patch_res = requests.patch(patch_url, headers=headers, json=update_data)
                    if patch_res.status_code == 200:
                        print(f"[Scan #{titel}] Fertig -> {update_data}")
                    else:
                        print(f"[Scan #{titel}] Fehler beim Zurückschreiben: {patch_res.text}")

        except Exception as e:
            print(f"Fehler im Polling-Loop: {e}")

        time.sleep(2)

if __name__ == "__main__":
    run_worker()