from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.approver_group import ApproverGroup
from app.models.user import UserRole
from app.repositories.approver_group import ApproverGroupRepository
from app.repositories.user import UserRepository
from app.schemas.approver_group import ApproverGroupCreate, ApproverGroupUpdate


class ApproverGroupService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.approver_group_repo = ApproverGroupRepository(db)
        self.user_repo = UserRepository(db)

    async def create_approver_group(self, group_data: ApproverGroupCreate) -> ApproverGroup:
        """Создает группу аппруверов"""

        # Проверка на существование группы для этого экспериментатора
        existing = await self.approver_group_repo.get_by_experimenter_id(group_data.experimenter_id)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.APPROVER_GROUP_ALREADY_EXISTS,
                message=f"Группа аппруверов для экспериментатора {group_data.experimenter_id} уже существует",
            )

        users_raw = [await self.user_repo.get_by_id(user_id) for user_id in group_data.approver_ids]
        if not users_raw or any(user is None for user in users_raw):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.USER_NOT_FOUND,
                message=f"Пользователи с ID {group_data.approver_ids} не найдены",
            )
        users = [user for user in users_raw if user is not None]
        # Проверяем роли аппруверов (допустимы APPROVER и ADMIN)
        invalid_roles = [
            user.id for user in users if user.role not in (UserRole.APPROVER, UserRole.ADMIN)
        ]
        if invalid_roles:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=f"Некорректные роли аппруверов: {invalid_roles}",
            )
        # Проверяем, что порог одобрений не больше количества аппруверов
        if group_data.min_approvals_required > len(users):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="min_approvals_required не может превышать количество аппруверов",
            )

        group = ApproverGroup(
            experimenter_id=group_data.experimenter_id,
            approvers=users,
            min_approvals_required=group_data.min_approvals_required,
        )

        created_group = await self.approver_group_repo.create(group)
        return created_group

    async def get_approver_group_for_experimenter(self, experimenter_id: str) -> ApproverGroup:
        group = await self.approver_group_repo.get_by_experimenter_id(experimenter_id)
        experimenter = await self.user_repo.get_by_id(experimenter_id)

        if not experimenter:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.USER_NOT_FOUND,
                message=f"Экспериментатор {experimenter_id} не найдена",
            )

        if not group:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVER_GROUP_NOT_FOUND,
                message=f"Группа аппруверов для экспериментатора {experimenter_id} не найдена",
            )

        return group

    async def update_approver_group(
        self, group_id: str, group_data: ApproverGroupUpdate
    ) -> ApproverGroup:
        group = await self.approver_group_repo.get(group_id)
        if not group:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVER_GROUP_NOT_FOUND,
                message=f"Группа аппруверов с ID {group_id} не найдена",
            )
        if group_data.approver_ids is not None:
            users_raw = [
                await self.user_repo.get_by_id(user_id) for user_id in group_data.approver_ids
            ]
            if not users_raw or any(user is None for user in users_raw):
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.USER_NOT_FOUND,
                    message=f"Пользователи с ID {group_data.approver_ids} не найдены",
                )
            else:
                users = [user for user in users_raw if user is not None]
                # Проверяем роли аппруверов (допустимы APPROVER и ADMIN)
                invalid_roles = [
                    user.id
                    for user in users
                    if user.role not in (UserRole.APPROVER, UserRole.ADMIN)
                ]
                if invalid_roles:
                    raise ApiHTTPException(
                        status_code=400,
                        code=ErrorCode.BAD_REQUEST,
                        message=f"Некорректные роли аппруверов: {invalid_roles}",
                    )
                group.approvers = users
        if group_data.min_approvals_required is not None:
            # Проверяем, что порог не больше количества аппруверов
            approver_count = len(group.approvers) if group.approvers else 0
            if group_data.min_approvals_required > approver_count:
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="min_approvals_required не может превышать количество аппруверов",
                )
            group.min_approvals_required = group_data.min_approvals_required

        updated_group = await self.approver_group_repo.update(group)
        return updated_group
