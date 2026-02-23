from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.approval import Approval, ApprovalStatus
from app.models.experiment import ExperimentStatus
from app.repositories.approval import ApprovalRepository
from app.repositories.approver_group import ApproverGroupRepository
from app.repositories.experiment import ExperimentRepository
from app.repositories.user import UserRepository


class ApprovalService:
    """Сервис для управления процессом одобрения экспериментов."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.approval_repo = ApprovalRepository(db)
        self.approver_group_repo = ApproverGroupRepository(db)
        self.user_repo = UserRepository(db)
        self.experiment_repo = ExperimentRepository(db)

    async def get_eligible_approvers(self, experimenter_id: str) -> tuple[list[str], int]:
        """Получить список аппруверов и минимальный порог для экспериментатора.

        Returns:
            tuple[list[str], int]: (список ID аппруверов, минимальный порог одобрений)
        """
        # Проверяем, есть ли настроенная группа аппруверов
        approver_group = await self.approver_group_repo.get_by_experimenter_id(experimenter_id)

        if approver_group:
            return [
                approver.id for approver in approver_group.approvers
            ], approver_group.min_approvals_required

        admins = await self.user_repo.get_admins()
        if not admins:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVAL_NOT_FOUND,
                message="Нет доступных аппруверов",
            )
        return [admin.id for admin in admins], len(admins)

    async def request_approval(self, experiment_id: str, experimenter_id: str) -> list[Approval]:
        """Создать запросы на одобрение для эксперимента.

        Args:
            experiment_id: ID эксперимента
            experimenter_id: ID экспериментатора

        Returns:
            list[Approval]: Созданные записи одобрений
        """
        approver_ids, _ = await self.get_eligible_approvers(experimenter_id)

        if not approver_ids:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.INVALID_APPROVER,
                message="Нет доступных аппруверов для этого экспериментатора",
            )

        approvals = []
        for approver_id in approver_ids:
            # Проверяем, не существует ли уже запрос
            existing = await self.approval_repo.get_by_experiment_and_approver(
                experiment_id, approver_id
            )
            if not existing:
                approval = Approval(
                    experiment_id=experiment_id,
                    approver_id=approver_id,
                    status=ApprovalStatus.PENDING,
                )
                created = await self.approval_repo.create(approval)
                approvals.append(created)

        return approvals

    async def approve_experiment(
        self, experiment_id: str, approver_id: str, comment: str | None = None
    ) -> Approval:
        """Одобрить эксперимент.

        Args:
            experiment_id: ID эксперимента
            approver_id: ID аппрувера
            comment: Комментарий (опционально)

        Returns:
            Approval: Обновленная запись одобрения
        """
        approval = await self.approval_repo.get_by_experiment_and_approver(
            experiment_id, approver_id
        )

        if not approval:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVAL_NOT_FOUND,
                message="Запрос на одобрение не найден",
            )

        if approval.status != ApprovalStatus.PENDING:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.APPROVAL_ALREADY_EXISTS,
                message=f"Одобрение уже обработано: {approval.status.value}",
            )

        approval.status = ApprovalStatus.APPROVED
        approval.comment = comment
        updated_approval = await self.approval_repo.update(approval)

        # Обновляем статус эксперимента при необходимости
        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if experiment and experiment.current_version:
            current_count = await self.approval_repo.count_approvals(experiment_id)
            _, min_required = await self.get_eligible_approvers(experiment.created_by_id)

            experiment.approval_count = current_count
            if (
                current_count >= min_required
                and experiment.current_version.status == ExperimentStatus.PENDING_APPROVAL
            ):
                experiment.current_version.status = ExperimentStatus.APPROVED

            await self.experiment_repo.update(experiment)

        return updated_approval

    async def reject_experiment(
        self, experiment_id: str, approver_id: str, comment: str | None = None
    ) -> Approval:
        """Отклонить эксперимент.

        Args:
            experiment_id: ID эксперимента
            approver_id: ID аппрувера
            comment: Комментарий (опционально)

        Returns:
            Approval: Обновленная запись одобрения
        """
        approval = await self.approval_repo.get_by_experiment_and_approver(
            experiment_id, approver_id
        )

        if not approval:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVAL_NOT_FOUND,
                message="Запрос на одобрение не найден",
            )

        if approval.status != ApprovalStatus.PENDING:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.APPROVAL_ALREADY_EXISTS,
                message=f"Одобрение уже обработано: {approval.status.value}",
            )

        approval.status = ApprovalStatus.REJECTED
        approval.comment = comment
        updated_approval = await self.approval_repo.update(approval)

        # Обновляем статус эксперимента при необходимости
        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if experiment and experiment.current_version:
            if experiment.current_version.status == ExperimentStatus.PENDING_APPROVAL:
                experiment.current_version.status = ExperimentStatus.REJECTED
            await self.experiment_repo.update(experiment)

        return updated_approval

    async def request_changes(
        self, experiment_id: str, approver_id: str, comment: str | None = None
    ) -> Approval:
        """Запросить доработки по эксперименту.

        Возвращает эксперимент в статус DRAFT.
        """
        approval = await self.approval_repo.get_by_experiment_and_approver(
            experiment_id, approver_id
        )

        if not approval:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.APPROVAL_NOT_FOUND,
                message="Запрос на одобрение не найден",
            )

        if approval.status != ApprovalStatus.PENDING:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.APPROVAL_ALREADY_EXISTS,
                message=f"Одобрение уже обработано: {approval.status.value}",
            )

        approval.status = ApprovalStatus.REJECTED
        approval.comment = comment
        updated_approval = await self.approval_repo.update(approval)

        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if (
            experiment
            and experiment.current_version
            and experiment.current_version.status == ExperimentStatus.PENDING_APPROVAL
        ):
            experiment.current_version.status = ExperimentStatus.DRAFT
            await self.experiment_repo.update(experiment)

        return updated_approval

    async def check_approval_status(
        self, experiment_id: str, experimenter_id: str
    ) -> tuple[bool, int, int]:
        """Проверить статус одобрения эксперимента.

        Args:
            experiment_id: ID эксперимента
            experimenter_id: ID экспериментатора

        Returns:
            tuple[bool, int, int]: (достаточно ли одобрений, текущее кол-во, требуемое кол-во)
        """
        _, min_required = await self.get_eligible_approvers(experimenter_id)
        current_count = await self.approval_repo.count_approvals(experiment_id)

        return current_count >= min_required, current_count, min_required

    async def get_pending_approvals(self, approver_id: str) -> list[Approval]:
        """Получить список ожидающих одобрений для аппрувера.

        Args:
            approver_id: ID аппрувера

        Returns:
            list[Approval]: Список ожидающих одобрений
        """
        return await self.approval_repo.get_pending_for_approver(approver_id)
