from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.user import User, UserRole
from app.repositories.user import UserRepository
from app.schemas.user import Token, TokenData, UserCreate

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class AuthService:
    """Сервис для аутентификации и управления пользователями."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.user_repo = UserRepository(db)

    @staticmethod
    def hash_password(password: str) -> str:
        """Хеширование пароля.

        Args:
            password: Пароль в открытом виде

        Returns:
            str: Хешированный пароль
        """
        return str(pwd_context.hash(password))

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Проверка пароля.

        Args:
            plain_password: Пароль в открытом виде
            hashed_password: Хешированный пароль

        Returns:
            bool: True если пароль совпадает, иначе False
        """
        return bool(pwd_context.verify(plain_password, hashed_password))

    @staticmethod
    def create_access_token(user_id: str, expires_delta: timedelta | None = None) -> str:
        """Создание JWT токена.

        Args:
            user_id: ID пользователя
            expires_delta: Время жизни токена (опционально)

        Returns:
            str: JWT токен
        """
        if expires_delta:
            expire = datetime.now(UTC) + expires_delta
        else:
            expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        to_encode = {"sub": user_id, "exp": expire}
        encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
        return str(encoded_jwt)

    @staticmethod
    def decode_token(token: str) -> TokenData:
        """Декодирование JWT токена.

        Args:
            token: JWT токен

        Returns:
            TokenData: Данные из токена

        Raises:
            ApiHTTPException: Если токен невалидный
        """
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            user_id: str | None = payload.get("sub")
            if user_id is None:
                raise ApiHTTPException(
                    status_code=401,
                    code=ErrorCode.TOKEN_INVALID,
                    message="Невалидный токен",
                )
            return TokenData(user_id=user_id)
        except JWTError as e:
            raise ApiHTTPException(
                status_code=401,
                code=ErrorCode.TOKEN_INVALID,
                message="Невалидный токен",
            ) from e

    async def authenticate(self, email: str, password: str) -> Token:
        """Аутентификация пользователя.

        Args:
            email: Email пользователя
            password: Пароль в открытом виде

        Returns:
            Token: Токен доступа

        Raises:
            ApiHTTPException: Если неверные учетные данные или пользователь неактивен
        """
        user = await self.user_repo.get_by_email(email)

        if not user or not self.verify_password(password, user.hashed_password):
            raise ApiHTTPException(
                status_code=401,
                code=ErrorCode.INVALID_CREDENTIALS,
                message="Неверный email или пароль",
            )

        if not user.is_active:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.USER_INACTIVE,
                message="Пользователь деактивирован",
            )

        access_token = self.create_access_token(user.id)
        return Token(access_token=access_token)

    async def register_user(self, user_data: UserCreate, created_by_id: str | None = None) -> User:
        """Регистрация нового пользователя (только для Admin).

        Args:
            user_data: Данные для создания пользователя
            created_by_id: ID администратора, создавшего пользователя (опционально)

        Returns:
            User: Созданный пользователь

        Raises:
            ApiHTTPException: Если пользователь с таким email уже существует
        """
        # Проверка на существование пользователя
        existing = await self.user_repo.get_by_email(user_data.email)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.USER_ALREADY_EXISTS,
                message=f"Пользователь с email '{user_data.email}' уже существует",
            )

        # Создание пользователя
        hashed_password = self.hash_password(user_data.password)
        user = User(
            email=user_data.email,
            hashed_password=hashed_password,
            role=user_data.role,
            created_by_id=created_by_id,
        )

        return await self.user_repo.create(user)

    async def get_current_user(self, token: str) -> User:
        """Получение текущего пользователя по токену.

        Args:
            token: JWT токен

        Returns:
            User: Текущий пользователь

        Raises:
            ApiHTTPException: Если токен невалидный, пользователь не найден или неактивен
        """
        token_data = self.decode_token(token)

        if token_data.user_id is None:
            raise ApiHTTPException(
                status_code=401,
                code=ErrorCode.TOKEN_INVALID,
                message="Невалидный токен",
            )

        user = await self.user_repo.get(token_data.user_id)
        if not user:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.USER_NOT_FOUND,
                message="Пользователь не найден",
            )

        if not user.is_active:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.USER_INACTIVE,
                message="Пользователь деактивирован",
            )

        return user

    async def require_role(self, user: User, required_role: UserRole) -> None:
        """Проверка роли пользователя.

        Args:
            user: Пользователь
            required_role: Требуемая роль

        Raises:
            ApiHTTPException: Если у пользователя недостаточно прав
        """
        if user.role == UserRole.ADMIN:
            return

        role_hierarchy = {
            UserRole.ADMIN: 4,
            UserRole.EXPERIMENTER: 3,
            UserRole.APPROVER: 2,
            UserRole.VIEWER: 1,
        }

        if role_hierarchy.get(user.role, 0) < role_hierarchy.get(required_role, 0):
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.PERMISSION_DENIED,
                message=f"Требуется роль: {required_role.value}",
            )
