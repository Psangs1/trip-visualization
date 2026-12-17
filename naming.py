"""Places API suggests candidates; a vision model picks one or says unsure."""
import base64
import io
import json
import os
from pathlib import Path
import requests
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from models import NameChoice, NearbyResponse, Place, Stop
from stops import meters

register_heif_opener()
MODEL = os.getenv("VISION_MODEL", "claude-sonnet-5-5")
FIELDS = "places.id,places.displayName,places.location,places.primaryType,places.types"
IMAGES = {".jpg", ".jpeg", ".heic", ".png"}


def nearby(stop: Stop) -> list[Place]:
    r = requests.post(
        "https://places.googleapis.com/v1/places:searchNearby",
        headers={"X-Goog-Api-Key": os.environ["GOOGLE_MAPS_API_KEY"],
                 "X-Goog-FieldMask": FIELDS},
        json={"maxResultCount": 10, "rankPreference": "POPULARITY",
              "locationRestriction": {"circle": {
                  "center": stop.center.model_dump(), "radius": 200.0}}},
        timeout=30)
    r.raise_for_status()
    return NearbyResponse.model_validate(r.json()).places


def sample(paths: list[str], n: int = 4) -> list[str]:
    """Spread picks across the visit."""
    imgs = [p for p in paths if Path(p).suffix.lower() in IMAGES]
    if len(imgs) <= n:
        return imgs
    return [imgs[round(i * (len(imgs) - 1) / (n - 1))] for i in range(n)]


def image_block(path: str) -> dict:
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)  # re-encoding drops EXIF, including GPS
    data = base64.b64encode(buf.getvalue()).decode()
    return {"type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def choose(client, stop: Stop, places: list[Place]) -> NameChoice:
    unsure = NameChoice(place_id=None, confidence="low", evidence="no images or candidates")
    paths = sample(stop.photos)
    if not paths or not places:
        return unsure
    listing = [{"place_id": p.id, "name": p.displayName.text, "type": p.primaryType,
                "meters_away": round(meters(stop.center, p.location))} for p in places]
    prompt = ("Which candidate were these photos taken at? Judge from landmarks, signs and "
              "scenery. Do not identify people. Return place_id null if the photos don't "
              "support any candidate. Candidates:\n" + json.dumps(listing, ensure_ascii=False))
    res = client.messages.parse(
        model=MODEL, max_tokens=2000, output_format=NameChoice,
        messages=[{"role": "user", "content": [*map(image_block, paths),
                                               {"type": "text", "text": prompt}]}])
    choice = res.parsed_output
    if choice is None or (choice.place_id and choice.place_id not in {p.id for p in places}):
        return unsure.model_copy(update={"evidence": "invalid model answer"})
    return choice
