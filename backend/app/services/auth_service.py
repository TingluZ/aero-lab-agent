from sqlalchemy.orm import Session
from app.models.user import User
from app.common.exceptions import BusinessException
from app.schemas.auth import LoginRequest, LoginResponse, RegisterRequest
from app.schemas.user import UserResponse
from app.utils.password import verify_password, hash_password
from app.utils.jwt import create_access_token


def login(db: Session, data: LoginRequest):
    # query database based on user
    user = db.query(User).filter(User.username == data.username).first()

    # check if username and password are correct
    if not user or not verify_password(data.password, user.password):
        raise BusinessException(message="User name or Password is incorrect.")
    # verify the status of the account
    if user.status != 1:
        raise BusinessException(message="Account has been deactivated!")
    # create token
    token = create_access_token(user_id=user.id)
    return LoginResponse(token=token, user=UserResponse.model_validate(user))


def register(db: Session, data: RegisterRequest):
    # query database based on user
    user = db.query(User).filter(User.username == data.username).first()

    if user:
        raise BusinessException(message="User exist")

    user_model = User(
        username=data.username,
        password=hash_password(data.password),
        name=data.name or data.username,
        role="student",
        status=1,
    )
    db.add(user_model)
    db.commit()
    db.refresh(user_model)
