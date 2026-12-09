from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.services.files import abs_path
from app.web import require_login

router = APIRouter(dependencies=[Depends(require_login)])


@router.get("/media/{rel:path}")
def media(rel: str) -> FileResponse:
    try:
        path = abs_path(rel)
    except ValueError as exc:
        raise HTTPException(404) from exc
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})
