from tkinter.tix import Form
from pydantic import BaseModel
from fastapi import UploadFile, File
class FaceEnroll(BaseModel):
    olb_id: str = Form(...), 
    file: UploadFile = File(...)

class FaceMatch(BaseModel):
    olb_id: str = Form(...), 
    file: UploadFile = File(...)
