"""Usage: python main.py album.zip [--group-only]"""
import argparse
import tempfile
import zipfile
from pathlib import Path
from ingest import ingest
from stops import build_trip

MAX_PHOTOS = 2000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("album", type=Path)
    ap.add_argument("--group-only", action="store_true", help="no API calls")
    ap.add_argument("--out", type=Path, default=Path("stops.json"))
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(args.album) as z:
            z.extractall(tmp)
        photos, undated = ingest(Path(tmp))
        if len(photos) > MAX_PHOTOS:
            raise SystemExit(f"{len(photos)} photos; current limit is {MAX_PHOTOS}")
        trip = build_trip(photos)
        trip.unplaced += undated
        no_gps = sum(p.location_source in (None, "inferred_from_time") for p in photos)
        print(f"{len(photos)} dated files, {no_gps} without GPS, {len(trip.stops)} stops")

        if not args.group_only:
            import anthropic
            from naming import choose, nearby
            client = anthropic.Anthropic()
            for s in (s for s in trip.stops if s.major):
                try:
                    places = nearby(s)
                    c = choose(client, s, places)
                except Exception as err:
                    print(f"stop {s.stop_id}: failed ({err})")
                    continue
                s.place_id, s.confidence = c.place_id, c.confidence
                # Google's names are shown, not saved: only place_id goes to disk
                name = next((p.displayName.text for p in places if p.id == c.place_id), "unsure")
                print(f"stop {s.stop_id} {s.start:%d %b %H:%M} UTC: {name} "
                      f"({c.confidence}) [Google Maps] {c.evidence}")

        for s in trip.stops:  # temp paths -> paths inside the ZIP
            s.photos = [str(Path(p).relative_to(tmp)) for p in s.photos]
        trip.unplaced = [str(Path(p).relative_to(tmp)) for p in trip.unplaced]
        args.out.write_text(trip.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
