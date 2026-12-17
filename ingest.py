"""Unzipped album -> list[Photo]. Needs the ExifTool binary."""
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from models import LatLng, Photo, TakeoutSidecar, TimeSource

MEDIA = {".jpg", ".jpeg", ".heic", ".png", ".mp4", ".mov"}


def load_sidecars(root: Path) -> dict:
    out = {}
    for f in root.rglob("*.json"):
        try:
            s = TakeoutSidecar.model_validate_json(f.read_bytes())
        except ValueError:
            continue  # album metadata and other JSON
        out[(f.parent, s.title)] = s
    return out


def read_exif(root: Path) -> list[dict]:
    cmd = ["exiftool", "-json", "-n", "-r", "-api", "QuickTimeUTC", "-DateTimeOriginal",
           "-OffsetTimeOriginal", "-CreationDate", "-CreateDate", "-GPSDateTime",
           "-GPSLatitude", "-GPSLongitude", str(root)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return json.loads(res.stdout or "[]")


def parse(value, offset=""):
    if not value:
        return None
    text = str(value) + (offset if offset and str(value)[-6] not in "+-" else "")
    text = text.replace("Z", "+00:00")
    for fmt in ("%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S.%f%z",
                "%Y:%m:%d %H:%M:%S", "%Y:%m:%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def pick_time(e: dict, side):
    local = parse(e.get("DateTimeOriginal"), e.get("OffsetTimeOriginal", ""))
    video = parse(e.get("CreationDate")) or parse(e.get("CreateDate"))
    for t in (local, video):
        if t and t.tzinfo:
            return t, TimeSource.EXIF_OFFSET
    if side and side.photoTakenTime:
        return datetime.fromtimestamp(side.photoTakenTime.timestamp, timezone.utc), TimeSource.TAKEOUT
    gps = parse(e.get("GPSDateTime"))
    if gps:
        return gps.replace(tzinfo=gps.tzinfo or timezone.utc), TimeSource.EXIF_GPS
    if local or video:
        return (local or video).replace(tzinfo=timezone.utc), TimeSource.LOCAL_ASSUMED_UTC
    return None, None


def pick_location(e: dict, side):
    for lat, lng, src in (
        (e.get("GPSLatitude"), e.get("GPSLongitude"), "exif"),
        (side and side.geoData and side.geoData.latitude,
         side and side.geoData and side.geoData.longitude, "takeout"),
    ):
        # 0,0 is how "no location" is often written
        if lat is not None and lng is not None and (lat or lng):
            return LatLng(latitude=lat, longitude=lng), src
    return None, None


def ingest(root: Path):
    sidecars = load_sidecars(root)
    photos, undated = [], []
    for e in read_exif(root):
        p = Path(e["SourceFile"])
        if p.suffix.lower() not in MEDIA:
            continue
        side = sidecars.get((p.parent, p.name))
        taken, source = pick_time(e, side)
        if not taken:
            undated.append(str(p))
            continue
        loc, loc_source = pick_location(e, side)
        photos.append(Photo(path=str(p), taken_at=taken.astimezone(timezone.utc),
                            time_source=source, location=loc, location_source=loc_source))
    return sorted(photos, key=lambda x: x.taken_at), undated
