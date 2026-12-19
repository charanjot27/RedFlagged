"""Amazon Rekognition names famous people in a picture (FaceRecognizer port).

Used only by the fake celebrity endorsement check, and only when the picture's words push money.
"""

from __future__ import annotations

from typing import Any

from redflagged.adapters.aws_errors import call
from redflagged.adapters.aws_images import fit_image
from redflagged.application.ports import FamousFace

MAX_BYTES = 5 * 1024 * 1024  # RecognizeCelebrities limit for images sent as bytes
MAX_SIDE = 4096


class RekognitionFaces:
    def __init__(self, client: Any) -> None:
        self.client = client

    def famous_faces(self, image: bytes) -> list[FamousFace]:
        picture = {"Bytes": fit_image(image, MAX_BYTES, MAX_SIDE)}
        resp = call("rekognition", self.client.recognize_celebrities, Image=picture)
        return [
            FamousFace(str(face.get("Name", "")), float(face.get("MatchConfidence", 0)))
            for face in resp.get("CelebrityFaces", [])
            if face.get("Name")
        ]
