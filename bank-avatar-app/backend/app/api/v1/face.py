from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from app.services.face_service import enroll_face, match_face

router = APIRouter()


@router.post("/enroll")
async def enroll(olb_id: str = Form(...), file: UploadFile = File(...)):
    try:
        success = await enroll_face(olb_id, file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not success:
        raise HTTPException(status_code=400, detail="No face detected")
    return {"message": "Face enrolled successfully"}


@router.post("/match")
async def match(olb_id: str = Form(...), file: UploadFile = File(...)):
    try:
        ok, confidence = await match_face(olb_id, file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not ok:
        raise HTTPException(
            status_code=401,
            detail="Face match failed",
            headers={"X-Confidence": str(confidence)},
        )
    return {"message": "Face match success", "confidence": confidence}


@router.get("/health")
async def health():
    return {"status": "ok", "models_loaded": True}
