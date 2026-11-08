"""電話簿 API。號碼可見範圍見 phonebook.py；寫入一律檢查 CSRF（由各依賴處理）與格式。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import phonebook as pb
from .db import Member, get_db
from .schemas import PhoneIn
from .security import admin_active, current_admin, current_member

router = APIRouter(prefix="/api/phonebook")


def _viewer(request: Request, db: Session):
    if admin_active(request):
        return None, True
    return current_member(request, db), False


@router.get("")
def phonebook(request: Request, db: Session = Depends(get_db)):
    viewer, is_admin = _viewer(request, db)
    return {
        "full": is_admin or pb.can_see_all(viewer),
        "is_admin": is_admin,
        "me": {"name": viewer.name, "phone": viewer.phone} if viewer else None,
        "entries": pb.visible_for(db, viewer, is_admin),
    }


@router.put("/me")
def set_my_phone(body: PhoneIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    member.phone = body.phone
    db.commit()
    return {"ok": True, "phone": member.phone}


@router.put("/{member_id}", dependencies=[Depends(current_admin)])
def set_phone(member_id: int, body: PhoneIn, db: Session = Depends(get_db)):
    """管理員代填或修改。"""
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    m.phone = body.phone
    db.commit()
    return {"ok": True}
