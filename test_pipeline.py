"""Offline test: synthetic album, fake Places data and fake model. No keys needed."""
import subprocess, sys, tempfile, zipfile, json
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from models import NameChoice, NearbyResponse, Stop
import naming

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    zpath = d / "a.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        def add(name, ts, lat, lng):
            Image.new("RGB", (40, 40)).save(d / name)
            z.write(d / name, name)
            z.writestr(name + ".supplemental-metadata.json", json.dumps(
                {"title": name, "photoTakenTime": {"timestamp": str(ts)},
                 "geoData": {"latitude": lat, "longitude": lng}}))
        t = 1780000000
        for i in range(6):
            add(f"louvre{i}.jpg", t + i * 600, 48.8606, 2.3376)
        add("nogps.jpg", t + 700, 0, 0)
        for i in range(6):
            add(f"eiffel{i}.jpg", t + 20000 + i * 600, 48.8584, 2.2945)
    out = d / "s.json"
    subprocess.run([sys.executable, "main.py", str(zpath), "--group-only", "--out", str(out)], check=True)
    trip = json.loads(out.read_text())
    assert [len(s["photos"]) for s in trip["stops"]] == [7, 6], trip
    assert not trip["unplaced"]

    stop = Stop.model_validate(trip["stops"][0])
    stop.photos = [str(d / p) for p in stop.photos]
    places = NearbyResponse.model_validate({"places": [{"id": "abc", "displayName": {"text": "Louvre"},
        "location": {"latitude": 48.8606, "longitude": 2.3376}}]}).places
    def fake(pid):
        answer = NameChoice(place_id=pid, confidence="high", evidence="test")
        return SimpleNamespace(messages=SimpleNamespace(
            parse=lambda **k: SimpleNamespace(parsed_output=answer)))
    assert naming.choose(fake("abc"), stop, places).place_id == "abc"
    assert naming.choose(fake("made-up"), stop, places).place_id is None
    assert NearbyResponse.model_validate({}).places == []
print("all tests passed")
