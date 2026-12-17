"""Sequential grouping: keeps two visits to the same place separate."""
from datetime import timedelta
from math import asin, cos, radians, sin, sqrt
from models import LatLng, Photo, Stop, Trip

MAX_RADIUS_M = 200
MAX_GAP = timedelta(hours=2)
NO_GPS_WINDOW = timedelta(minutes=30)


def meters(a: LatLng, b: LatLng) -> float:
    p1, p2 = radians(a.latitude), radians(b.latitude)
    h = (sin((p2 - p1) / 2) ** 2 +
         cos(p1) * cos(p2) * sin(radians(b.longitude - a.longitude) / 2) ** 2)
    return 2 * 6371000 * asin(sqrt(h))


def center(photos):
    return LatLng(latitude=sum(p.location.latitude for p in photos) / len(photos),
                  longitude=sum(p.location.longitude for p in photos) / len(photos))


def group(photos: list[Photo]) -> list[list[Photo]]:
    groups = []
    for p in (p for p in photos if p.location):
        g = groups[-1] if groups else None
        if (g and p.taken_at - g[-1].taken_at <= MAX_GAP
                and meters(center(g), p.location) <= MAX_RADIUS_M):
            g.append(p)
        else:
            groups.append([p])
    # merge neighbours at the same place (e.g. either side of a long lunch)
    merged = []
    for g in groups:
        if (merged and g[0].taken_at - merged[-1][-1].taken_at <= 2 * MAX_GAP
                and meters(center(merged[-1]), center(g)) <= MAX_RADIUS_M):
            merged[-1].extend(g)
        else:
            merged.append(g)
    return merged


def build_trip(photos: list[Photo]) -> Trip:
    groups = group(photos)
    centers = [center(g) for g in groups]  # from real GPS only
    spans = [(g[0].taken_at, g[-1].taken_at) for g in groups]
    unplaced = []
    for p in (p for p in photos if not p.location):
        gaps = [max(s - p.taken_at, p.taken_at - e, timedelta()) for s, e in spans]
        i = min(range(len(gaps)), key=gaps.__getitem__) if gaps else None
        if i is None or gaps[i] > NO_GPS_WINDOW:
            unplaced.append(p.path)
            continue
        p.location, p.location_source = centers[i], "inferred_from_time"
        groups[i].append(p)

    stops = []
    for i, g in enumerate(groups):
        g.sort(key=lambda p: p.taken_at)
        start, end = g[0].taken_at, g[-1].taken_at
        minutes = (end - start).total_seconds() / 60
        scenes = len({int(p.taken_at.timestamp() // 120) for p in g})  # bursts count once
        score = min(minutes / 60, 3) + min(scenes / 5, 3) + min(len(g) / 20, 1)
        stops.append(Stop(stop_id=i, start=start, end=end, center=centers[i],
                          photos=[p.path for p in g], score=round(score, 2),
                          major=score >= 1.0))
    return Trip(stops=stops, unplaced=unplaced)
