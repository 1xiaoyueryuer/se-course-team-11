from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from identity_service.api.deps import get_current_user
from identity_service.db import get_db
from identity_service.models import User
from identity_service.schemas import (
    ChangePasswordIn,
    LoginIn,
    MessageOut,
    RegisterIn,
    SessionOut,
    UserOut,
)
from identity_service import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> SessionOut:
    return auth_service.register_student(db, payload)


@router.post("/login", response_model=SessionOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> SessionOut:
    return auth_service.login(db, payload)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/password", response_model=MessageOut)
def change_password(
    payload: ChangePasswordIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageOut:
    auth_service.change_password(db, current_user, payload.current_password, payload.new_password)
    return MessageOut(message="密码已修改")
