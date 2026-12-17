"""One set of data models shared by every stage. External JSON is converted at the edges."""
from datetime import datetime
from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class External(BaseModel):
    """Third-party payloads: ignore fields we don't use so new ones don't break us."""
    model_config = ConfigDict(extra="ignore")


class LatLng(External):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


# Google Photos Picker API (mediaItems.list). No location field exists.
class PickerMetadata(External):
    width: Optional[int] = None
    height: Optional[int] = None
    cameraMake: Optional[str] = None
    cameraModel: Optional[str] = None


class PickerFile(External):
    baseUrl: str
    mimeType: str
    filename: str
    mediaFileMetadata: Optional[PickerMetadata] = None


class PickedMediaItem(External):
    id: str
    createTime: datetime
    type: Literal["TYPE_UNSPECIFIED", "PHOTO", "VIDEO"]
    mediaFile: PickerFile


# Google Takeout JSON file that sits next to a photo
class TakeoutTime(External):
    timestamp: int


class TakeoutSidecar(External):
    title: str
    photoTakenTime: Optional[TakeoutTime] = None
    geoData: Optional[LatLng] = None


# Places API (New) searchNearby
class LocalizedText(External):
    text: str
    languageCode: Optional[str] = None


class Place(External):
    id: str
    displayName: LocalizedText
    location: LatLng
    primaryType: Optional[str] = None
    types: list[str] = []


class NearbyResponse(External):
    places: list[Place] = []  # Google omits the key when nothing matches


# Our internal records
class TimeSource(str, Enum):
    EXIF_OFFSET = "exif_offset"
    TAKEOUT = "takeout"
    EXIF_GPS = "exif_gps"
    LOCAL_ASSUMED_UTC = "local_assumed_utc"


class Photo(Strict):
    path: str
    taken_at: datetime  # always timezone-aware UTC
    time_source: TimeSource
    location: Optional[LatLng] = None
    location_source: Optional[Literal["exif", "takeout", "inferred_from_time"]] = None


class NameChoice(Strict):
    """What the vision model must return."""
    place_id: Optional[str]  # None means unsure
    confidence: Literal["high", "medium", "low"]
    evidence: str


class Stop(Strict):
    stop_id: int
    start: datetime
    end: datetime
    center: LatLng
    photos: list[str]
    score: float = 0
    major: bool = False
    place_id: Optional[str] = None
    confidence: Optional[Literal["high", "medium", "low"]] = None
    user_label: Optional[str] = None


class Trip(Strict):
    stops: list[Stop]
    unplaced: list[str]
