"""Offline test runner: built-in smoke test or JSON test cases via main.py --group-only."""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from models import NameChoice, NearbyResponse, Stop
import naming


def build_zip(work_dir: Path, photos: list[dict]) -> Path:
    zpath = work_dir / "album.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for idx, p in enumerate(photos):
            name = p["filename"]
            local_path = work_dir / f"{idx}_{Path(name).name}"
            Image.new("RGB", (40, 40)).save(local_path, format="JPEG")
            z.write(local_path, name)

            sidecar: dict = {"title": Path(name).name}
            if p.get("timestamp") is not None:
                ts = p["timestamp"]
                if isinstance(ts, str):
                    ts = int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp())
                sidecar["photoTakenTime"] = {"timestamp": str(ts)}
            if p.get("lat") is not None and p.get("lng") is not None:
                sidecar["geoData"] = {"latitude": p["lat"], "longitude": p["lng"]}
            z.writestr(name + ".supplemental-metadata.json", json.dumps(sidecar))
    return zpath


def run_case(case: dict) -> tuple[bool, list[str], dict]:
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        zpath = build_zip(d, case["photos"])
        out = d / "out.json"
        subprocess.run(
            [sys.executable, "main.py", str(zpath), "--group-only", "--out", str(out)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        trip = json.loads(out.read_text())

    expect = case.get("expect", {})
    stops = trip["stops"]
    actual = {
        "stop_count": len(stops),
        "stop_photo_counts": [len(s["photos"]) for s in stops],
        "major_stop_count": sum(1 for s in stops if s["major"]),
        "major_flags": [s["major"] for s in stops],
        "unplaced_count": len(trip["unplaced"]),
    }

    failures = []
    for key in ("stop_count", "stop_photo_counts", "major_stop_count", "major_flags", "unplaced_count"):
        if key in expect and actual[key] != expect[key]:
            failures.append(f"{key}: expected {expect[key]}, got {actual[key]}")
    if "stop_photo_orders" in expect:
        actual_orders = [s["photos"] for s in stops]
        if actual_orders != expect["stop_photo_orders"]:
            failures.append(f"stop_photo_orders: expected {expect['stop_photo_orders']}, got {actual_orders}")

    return not failures, failures, actual


def run_builtin_test():
    t = 1780000000
    photos = [
        *({"filename": f"louvre{i}.jpg", "timestamp": t + i * 600, "lat": 48.8606, "lng": 2.3376} for i in range(6)),
        {"filename": "nogps.jpg", "timestamp": t + 700, "lat": 0, "lng": 0},
        *({"filename": f"eiffel{i}.jpg", "timestamp": t + 20000 + i * 600, "lat": 48.8584, "lng": 2.2945} for i in range(6)),
    ]
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        zpath = build_zip(d, photos)
        out = d / "s.json"
        subprocess.run([sys.executable, "main.py", str(zpath), "--group-only", "--out", str(out)], check=True)
        trip = json.loads(out.read_text())
        assert [len(s["photos"]) for s in trip["stops"]] == [7, 6], trip
        assert not trip["unplaced"]

        for p in trip["stops"][0]["photos"]:
            Image.new("RGB", (40, 40)).save(d / p)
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


def main():
    ap = argparse.ArgumentParser(description="Run built-in smoke test or a JSON file of test cases.")
    ap.add_argument("cases_file", nargs="?", type=Path, help="Path to JSON file containing test cases.")
    ap.add_argument("--report-only", action="store_true", help="Exit 0 even if expectations mismatch.")
    args = ap.parse_args()

    if not args.cases_file:
        run_builtin_test()
        return

    cases = json.loads(args.cases_file.read_text())
    passed = 0
    for case in cases:
        ok, failures, actual = run_case(case)
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {case['name']}: stops={actual['stop_count']} "
              f"counts={actual['stop_photo_counts']} major={actual['major_flags']} "
              f"unplaced={actual['unplaced_count']}")
        for f in failures:
            print(f"       {f}")
        if ok:
            passed += 1

    print(f"\n{passed}/{len(cases)} cases matched expectations")
    if passed != len(cases) and not args.report_only:
        sys.exit(1)


if __name__ == "__main__":
    main()
