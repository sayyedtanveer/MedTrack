from __future__ import annotations

from anyio import to_thread

from backend.app.application.shared.command_handler import ICommandHandler
from backend.app.application.tenant.commands.login_user import LoginUserCommand
from backend.app.application.tenant.handlers.results import LoginResult
from backend.app.domain.tenant.value_objects.email import Email
from backend.app.domain.tenant.repositories.user_repository_interface import IUserRepository
from backend.app.domain.tenant.repositories.tenant_repository_interface import ITenantRepository
from backend.app.domain.shared.exceptions.domain_exception import DomainException
from backend.app.infrastructure.security.password_hasher import IPasswordHasher


class LoginUserHandler(ICommandHandler[LoginUserCommand, LoginResult]):
    """Authenticate a user and return a JWT access token."""

    def __init__(
        self,
        user_repo: IUserRepository,
        tenant_repo: ITenantRepository,
        password_hasher: IPasswordHasher,
        jwt_handler,
    ) -> None:
        self._user_repo = user_repo
        self._tenant_repo = tenant_repo
        self._password_hasher = password_hasher
        self._jwt_handler = jwt_handler

    async def handle(self, command: LoginUserCommand) -> LoginResult:
        email = Email(address=command.email)
        user = await self._user_repo.get_by_email(email, command.tenant_id)
        
        tenant = await self._tenant_repo.get_by_tenant_id(command.tenant_id)

        if not tenant or not user or not await to_thread.run_sync(
            self._password_hasher.verify, command.password, user.hashed_password
        ):
            raise DomainException("Invalid email or password", code="AUTH_FAILED")

        if tenant.status == "pending":
            raise DomainException("Account pending approval", code="ACCOUNT_PENDING")
            
        if tenant.status == "suspended":
            raise DomainException("Account suspended", code="ACCOUNT_SUSPENDED")
            
        if tenant.status == "rejected":
            raise DomainException("Account rejected", code="ACCOUNT_REJECTED")

        if not tenant.is_active:
            raise DomainException("Invalid email or password", code="AUTH_FAILED")
        if not user.is_active:
            raise DomainException("Account is inactive", code="ACCOUNT_INACTIVE")

        # Build extra JWT claims for supplier / client portal users.
        # The tenant-scoped user lookup already loads both portal IDs.
        # Reuse that snapshot instead of querying the same user twice.
        extra: dict = {}
        sid = user.supplier_id
        if sid:
            extra["sid"] = str(sid)
        cid = user.client_id
        if cid:
            extra["cid"] = str(cid)

        access_token = self._jwt_handler.create_access_token(
            user_id=str(user.id),
            tenant_id=str(user.tenant_id),
            role=user.role,
            extra_claims=extra or None,
        )

        return LoginResult(
            access_token=access_token,
            token_type="bearer",
            user_id=str(user.id),
            tenant_id=str(user.tenant_id),
            email=str(user.email),
            role=user.role,
            full_name=user.full_name,
        )
