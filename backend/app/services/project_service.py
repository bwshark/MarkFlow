"""项目服务：项目 CRUD、成员与项目角色、归档、隔离校验（设计 §3.6 / 规格 §11.2）。

关键规则：
- ``task_type`` 创建时锁定（F-P0-01），更新接口显式拒绝（2002）；
- 项目创建者自动成为成员且角色为 ADMIN（成员关系覆盖 owner 情形）；
- 成员关系校验在 API 层（``deps.require_project_member``），service 侧提供
  ``get_checked`` 供内部复用。
"""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import get_project_member_or_403
from app.core.errors import AppError, ErrorCode
from app.models.project import TASK_TYPES, Project, ProjectMember
from app.models.user import ROLE_CODES, User
from app.schemas.common import Page, PageParams
from app.schemas.project import MemberAdd, MemberOut, ProjectCreate, ProjectOut, ProjectUpdate


class ProjectService:
    """项目域服务。"""

    @staticmethod
    def create(owner: User, dto: ProjectCreate, db: Session) -> ProjectOut:
        """创建项目（锁定 task_type）+ 创建者自动成为 ADMIN 成员。"""
        if dto.task_type not in TASK_TYPES:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"task_type 仅支持：{' / '.join(TASK_TYPES)}")
        project = Project(
            name=dto.name,
            description=dto.description,
            task_type=dto.task_type,
            status=1,
            storage_path="",  # flush 后按 project id 回填
            owner_user_id=owner.id,
        )
        db.add(project)
        db.flush()
        project.storage_path = f"projects/{project.id}"
        db.add(ProjectMember(project_id=project.id, user_id=owner.id, role_code="ADMIN"))
        db.commit()
        db.refresh(project)
        return ProjectService._to_out(project, my_role="ADMIN")

    @staticmethod
    def list_for_user(user: User, params: PageParams, db: Session) -> Page[ProjectOut]:
        """我的项目列表（owner 或成员；含我的角色）。"""
        member_project_ids = select(ProjectMember.project_id).where(
            ProjectMember.user_id == user.id
        )
        stmt = (
            select(Project, ProjectMember.role_code)
            .outerjoin(
                ProjectMember,
                (ProjectMember.project_id == Project.id) & (ProjectMember.user_id == user.id),
            )
            .where(
                Project.deleted_at.is_(None),
                or_(Project.owner_user_id == user.id, ProjectMember.user_id == user.id),
            )
            .order_by(Project.id.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        rows = db.execute(stmt).all()
        total = db.scalar(
            select(func.count(Project.id)).where(
                Project.deleted_at.is_(None),
                or_(Project.owner_user_id == user.id, Project.id.in_(member_project_ids)),
            )
        )
        items = [
            ProjectService._to_out(project, my_role=role_code or "ADMIN")
            for project, role_code in rows
        ]
        return Page[ProjectOut](
            items=items,
            total=total or 0,
            page=params.page,
            page_size=params.page_size,
        )

    @staticmethod
    def get_checked(project_id: int, user: User, db: Session) -> Project:
        """项目详情（成员校验；非成员统一 403 不泄露存在性）。"""
        get_project_member_or_403(db, user, project_id)
        return ProjectService._get_or_404(project_id, db)

    @staticmethod
    def update(user: User, project_id: int, dto: ProjectUpdate, db: Session) -> ProjectOut:
        """编辑项目（task_type 显式拒绝，2002）。"""
        project = ProjectService.get_checked(project_id, user, db)
        if dto.task_type is not None:
            raise AppError(ErrorCode.TASK_TYPE_LOCKED)
        if dto.name is not None:
            project.name = dto.name
        if dto.description is not None:
            project.description = dto.description
        db.commit()
        db.refresh(project)
        return ProjectService._to_out(project, my_role=ProjectService._role_of(user, project_id, db))

    @staticmethod
    def add_member(project_id: int, dto: MemberAdd, db: Session) -> MemberOut:
        """添加成员并设项目内角色。

        Raises:
            AppError: 用户不存在（1005）/ 成员已存在（2003）/ 无效项目角色（9004）。
        """
        if dto.role_code not in ROLE_CODES:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"无效项目角色：{dto.role_code}（可选：{' / '.join(ROLE_CODES)}）",
            )
        user = db.get(User, dto.user_id)
        if user is None or user.deleted_at is not None:
            raise AppError(ErrorCode.USER_NOT_FOUND)
        exists = db.execute(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == dto.user_id,
            )
        ).first()
        if exists:
            raise AppError(ErrorCode.MEMBER_ALREADY_EXISTS)
        db.add(ProjectMember(project_id=project_id, user_id=dto.user_id, role_code=dto.role_code))
        db.commit()
        return MemberOut(user_id=user.id, display_name=user.display_name, role_code=dto.role_code)

    @staticmethod
    def remove_member(project_id: int, user_id: int, db: Session) -> None:
        """移除成员（不允许移除项目创建者）。"""
        member = db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
            )
        ).scalar_one_or_none()
        if member is None:
            raise AppError(ErrorCode.PROJECT_MEMBER_NOT_FOUND)
        project = ProjectService._get_or_404(project_id, db)
        if project.owner_user_id == user_id:
            raise AppError(ErrorCode.PERMISSION_DENIED, "不能移除项目创建者")
        db.delete(member)
        db.commit()

    @staticmethod
    def archive(project_id: int, db: Session) -> ProjectOut:
        """归档项目（status=2）。"""
        project = ProjectService._get_or_404(project_id, db)
        project.status = 2
        db.commit()
        db.refresh(project)
        return ProjectService._to_out(project)

    # ------------------------------------------------------------

    @staticmethod
    def _get_or_404(project_id: int, db: Session) -> Project:
        project = db.get(Project, project_id)
        if project is None or project.deleted_at is not None:
            raise AppError(ErrorCode.PROJECT_NOT_FOUND)
        return project

    @staticmethod
    def _role_of(user: User, project_id: int, db: Session) -> str | None:
        member = db.execute(
            select(ProjectMember.role_code).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user.id,
            )
        ).scalar_one_or_none()
        return member

    @staticmethod
    def _to_out(project: Project, my_role: str | None = None) -> ProjectOut:
        return ProjectOut(
            id=project.id,
            name=project.name,
            description=project.description,
            task_type=project.task_type,
            status=project.status,
            storage_path=project.storage_path,
            owner_user_id=project.owner_user_id,
            my_role=my_role,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
