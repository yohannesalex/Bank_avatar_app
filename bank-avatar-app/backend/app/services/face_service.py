import cv2
import numpy as np
from typing import Tuple
from fastapi import UploadFile

from app.db.mongo import db
from app.core.security import encrypt_vector, decrypt_vector
from app.core.config import settings
from app.utils.helpers import cosine_similarity
import logging
from insightface.app import FaceAnalysis

# -------- Model init --------
face_app = FaceAnalysis(name="buffalo_l")
face_app.prepare(ctx_id=0, det_size=(640, 640))

logger = logging.getLogger("bank-avatar")

def _image_from_upload(file: UploadFile) -> np.ndarray:
    """Convert uploaded file to OpenCV BGR image."""
    data = file.file.read()
    npimg = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(npimg, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Invalid image file")
    return img


def _get_largest_face(img: np.ndarray):
    faces = face_app.get(img)
    if not faces:
        return None
    return max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))


def _embed_face(face) -> list[float]:
    return face.embedding.astype("float32").tolist()


# ---------------- Public API ----------------

async def enroll_face(olb_id: str, file: UploadFile) -> bool:
    img = _image_from_upload(file)
    face = _get_largest_face(img)
    if face is None:
        return False

    emb = _embed_face(face)
    encrypted = encrypt_vector(emb)

    await db.users.update_one(
        {"olb_id": olb_id},
        {"$set": {"face_vector": encrypted}},
        upsert=True
    )
    return True


async def match_face(olb_id: str, file: UploadFile) -> Tuple[bool, float]:
    user = await db.users.find_one({"olb_id": olb_id})
    if not user or not user.get("face_vector"):
        return False, 0.0

    stored_vec = decrypt_vector(user["face_vector"])

    img = _image_from_upload(file)
    face = _get_largest_face(img)
    if face is None:
        return False, 0.0

    live_vec = _embed_face(face)
    score = cosine_similarity(stored_vec, live_vec)
    ok = score >= settings.FACE_CONFIDENCE_THRESHOLD
    print(f"Face match for {olb_id}: ok={ok}, score={score}")
    logger.info(f"Face match for {olb_id}: ok={ok}, score={score}")
    return ok, score
