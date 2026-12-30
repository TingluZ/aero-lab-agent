import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile

from app.common.exceptions import BusinessException
from app.common.response import Response
from app.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE, settings
from app.dependencies.auth import get_member
from app.models.user import User
from app.schemas.file import FileResponse

router = APIRouter(prefix="/files", tags=["File management"])


@router.post("/upload")
def upload(file: UploadFile = File(...), user: User = Depends(get_member)):
    """Upload a file (accounts only). Only images are served back, at /uploads/<name>, for
    avatars; other files are kept but never served publicly."""
    if not file.filename:
        raise BusinessException(message="File name cannot be empty.")

    original_name = os.path.basename(file.filename)

    ext = Path(original_name).suffix.lower()

    # check file type
    if ext not in ALLOWED_EXTENSIONS:
        raise BusinessException(message=f"Unsupported file extensions: {ext}")
    # check file size
    if file.size and file.size > MAX_FILE_SIZE:
        raise BusinessException(
            message=f"File size cannot exceed {MAX_FILE_SIZE // 1024 // 1024}MB"
        )
    # set unique file name
    # a full random name: served images can't be found by guessing
    disk_name = f"{uuid.uuid4().hex}{ext}"
    save_path = settings.UPLOAD_DIR / disk_name

    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    return Response.success(
        data=FileResponse(
            original_name=original_name,
            disk_name=disk_name,
            size=file.size,
            url=f"/uploads/{disk_name}",
        )
    )
