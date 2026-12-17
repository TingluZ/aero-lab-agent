from app.common.exceptions import BusinessException
from app.common.response import PageResponse
from app.models.user import User
from app.schemas.user import UserCreateRequest, UserResponse, UserUpdateRequest
from sqlalchemy.orm import Session
from operator import or_
from app.utils import password
from app.utils.password import hash_password, verify_password


def get_user_info(user: User) -> UserResponse:
    return UserResponse.model_validate(user)


def update_user_info(db: Session, user: User, data: UserUpdateRequest):

    user_dict = data.model_dump(
        exclude_none=True, exclude={"role", "status"}
    )  # pydantic object to dict
    for field, value in user_dict.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)

    return UserResponse.model_validate(user)


def update_password(db: Session, user: User, data: UserUpdateRequest):
    if not verify_password(password=data.old_password, hashed_password=user.password):
        raise BusinessException(message="Old password is wrong")
    if data.old_password == data.new_password:
        raise BusinessException(
            message="New password and old password need to be different"
        )
    user.password = hash_password(data.new_password)
    db.commit()


def get_user_page_list(
    db: Session, page: int, page_size: int, keywords: str | None = None
):

    # select * from user where username like %xxx% or name like %xxx%
    query = db.query(User)
    if keywords:
        query = query.filter(
            or_(User.username.ilike(f"%{keywords}%"), User.name.ilike(f"%{keywords}%"))
        )
    total = query.count()
    items = (
        query.order_by(User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return PageResponse(
        list=[UserResponse.model_validate(item) for item in items], total=total
    )


def create_user(db: Session, data: UserCreateRequest):
    """Create new user"""
    exist = db.query(User).filter(User.username == data.username).first()
    if exist:
        raise BusinessException(message="User already exists.")

    user = User(
        username=data.username,
        password=hash_password(data.password),
        name=data.name,
        role=data.role,
        email=data.email,
        phone=data.phone,
        avatar=data.avatar,
        status=data.status if data.status is not None else 1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return UserResponse.model_validate(user)


def update_user(db: Session, user_id: int, data: UserUpdateRequest):

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise BusinessException(message="User does not exist.")

    payload = data.model_dump(exclude_none=True)
    for filed, value in payload.items():
        setattr(user, filed, value)

    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


def delete_user(db: Session, user_id: int, current_user):
    if user_id == current_user.id:
        raise BusinessException("Cannot delete currently loggin account.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise BusinessException(message="User does not exists.")

    db.delete(user)
    db.commit()
