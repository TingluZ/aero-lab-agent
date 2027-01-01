from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.common.response import PageResponse
from app.models.user import User
from app.schemas.user import (
    PasswordUpdateRequest,
    UserAdminUpdate,
    UserCreateRequest,
    UserResponse,
    UserSelfUpdate,
)
from app.services import usage_service
from app.utils.password import hash_password, verify_password


def get_user_info(user: User) -> UserResponse:
    return UserResponse.model_validate(user)


def update_user_info(db: Session, user: User, data: UserSelfUpdate):
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


def update_password(db: Session, user: User, data: PasswordUpdateRequest):
    if not verify_password(data.old_password, user.password):
        raise BusinessException(message="Old password is wrong")
    if data.old_password == data.new_password:
        raise BusinessException(message="New password and old password need to be different")
    user.password = hash_password(data.new_password)
    db.commit()


def get_user_page_list(db: Session, page: int, page_size: int, keywords: str | None = None):
    query = db.query(User)
    if keywords:
        query = query.filter(
            or_(User.username.ilike(f"%{keywords}%"), User.name.ilike(f"%{keywords}%"))
        )
    total = query.count()
    items = query.order_by(User.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    last_seen = usage_service.last_seen(db, [i.id for i in items])
    return PageResponse(
        list=[
            UserResponse.model_validate(i).model_copy(update={"last_seen": last_seen.get(i.id)})
            for i in items
        ],
        total=total,
    )


def create_user(db: Session, data: UserCreateRequest):
    if db.query(User).filter(User.username == data.username).first():
        raise BusinessException(message="User already exists.")
    user = User(
        username=data.username,
        password=hash_password(data.password),
        name=data.name or data.username,
        role=data.role,
        email=data.email,
        phone=data.phone,
        avatar=data.avatar,
        status=data.status,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


def update_user(db: Session, user_id: int, data: UserAdminUpdate):
    user = db.get(User, user_id)
    if not user:
        raise BusinessException(message="User does not exist.")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


def delete_user(db: Session, user_id: int, current_user: User):
    if user_id == current_user.id:
        raise BusinessException("Cannot delete the account you are logged in with.")
    user = db.get(User, user_id)
    if not user:
        raise BusinessException(message="User does not exist.")
    db.delete(user)
    db.commit()
