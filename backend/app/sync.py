from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cryptography.fernet import InvalidToken
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.actual import Actual
from app.config import Settings
from app.consorsbank import Consorsbank
from app.contracts import Approval, BankCredentials, Transaction, UpstreamError
from app.models import Connection, Mapping, Run, RunStatus, WebhookConfig, now
from app.schemas import DateRange, RunView
from app.webhook import notify


class RequestError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


@dataclass
class Services:
    settings: Settings
    bank: Consorsbank
    actual: Actual

    def encrypt(self, value: str) -> str:
        return self.settings.cipher.encrypt(value.encode()).decode() if value else ""

    def decrypt(self, value: str) -> str:
        return self.settings.cipher.decrypt(value.encode()).decode() if value else ""

    def active_until(self, run: Run) -> datetime:
        return run.started_at + timedelta(
            minutes=self.settings.tan_session_timeout_minutes
        )

    def view(self, run: Run) -> RunView:
        assert run.id is not None
        status = run.status
        error = run.error
        expires_at = None
        if status == "tan_required":
            expires_at = self.active_until(run)
            if expires_at <= now():
                status = "expired"
                error = "Approval expired. Start a new sync."
        return RunView(
            id=run.id,
            mapping_id=run.mapping_id,
            status=status,
            started_at=run.started_at,
            finished_at=run.finished_at
            or (expires_at if status == "expired" else None),
            expires_at=expires_at,
            start_date=run.start_date,
            end_date=run.end_date,
            challenge_text=run.challenge_text if status == "tan_required" else "",
            approval_decoupled=run.approval_decoupled,
            error=error,
            imported=run.imported,
            updated=run.updated,
        )

    def lock_login(self, db: Session, conn: Connection) -> None:
        # A transaction lock covers duplicate records for the same Consorsbank login,
        # including requests arriving in another worker or replica.
        locked = db.execute(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:login, 0))"),
            {"login": f"consorsbank:{conn.user_id}"},
        ).scalar_one()
        if not locked:
            raise RequestError(
                409, "A sync is already running for this Consorsbank login."
            )

    @staticmethod
    def lock_actual(db: Session) -> None:
        # The HTTP wrapper loads budgets into one shared Actual client before
        # reading or importing. Serialize requests across backend replicas.
        db.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtextextended('fints-actual-sync:actual', 0))"
            )
        )

    def require_idle(
        self, db: Session, conn: Connection, *, all_for_login: bool = False
    ) -> None:
        query = (
            select(Run)
            .join(Mapping, col(Run.mapping_id) == col(Mapping.id))
            .join(Connection, col(Mapping.connection_id) == col(Connection.id))
            .where(Run.status == "tan_required")
        )
        scope = (
            Connection.user_id == conn.user_id
            if all_for_login
            else Connection.id == conn.id
        )
        active = db.exec(query.where(scope)).all()
        for run in active:
            if self.active_until(run) > now():
                raise RequestError(
                    409,
                    "A sync is already waiting for approval for this Consorsbank login.",
                )
            self.finish(run, "expired", "Approval expired. Start a new sync.")

    @staticmethod
    def finish(run: Run, status: RunStatus, error: str = "") -> None:
        run.status = status
        run.error = error
        run.finished_at = now()
        run.challenge_text = ""
        run.client_state = run.dialog_state = run.approval_state = None

    def start(
        self, db: Session, conn: Connection, mapping: Mapping, dates: DateRange
    ) -> RunView:
        self.lock_login(db, conn)
        self.require_idle(db, conn, all_for_login=True)
        today = datetime.now(ZoneInfo("Europe/Berlin")).date()
        start_date = dates.start_date or (dates.end_date or today) - timedelta(days=30)
        if start_date > today or (dates.end_date and dates.end_date > today):
            raise RequestError(422, "Choose dates up to today.")
        assert mapping.id is not None
        run = Run(mapping_id=mapping.id, start_date=start_date, end_date=dates.end_date)
        db.add(run)
        db.flush()
        try:
            result = self.bank.start(
                self.credentials(conn),
                mapping.bank_account_iban,
                start_date,
                dates.end_date,
            )
            self.accept_result(db, run, mapping, result)
        except UpstreamError as exc:
            self.finish(run, "failed", str(exc))
        except InvalidToken:
            self.finish(run, "failed", "Stored credentials could not be decrypted.")
        view = self.view(run)
        legacy = (
            db.exec(select(WebhookConfig).order_by(col(WebhookConfig.id))).first()
            if view.status == "tan_required" and not self.settings.webhook_url
            else None
        )
        db.commit()
        if view.status == "tan_required":
            notify(self.settings, legacy, view)
        return view

    def resume(
        self, db: Session, conn: Connection, mapping: Mapping, run: Run, tan: str = ""
    ) -> RunView:
        self.lock_login(db, conn)
        if run.status != "tan_required":
            return self.view(run)
        if self.active_until(run) <= now():
            self.finish(run, "expired", "Approval expired. Start a new sync.")
        else:
            if not run.approval_decoupled and not tan:
                raise RequestError(422, "Enter the TAN from your Consorsbank app.")
            try:
                cipher = self.settings.cipher
                if not (run.client_state and run.dialog_state and run.approval_state):
                    raise InvalidToken
                result = self.bank.resume(
                    self.credentials(conn),
                    Approval(
                        run.challenge_text,
                        cipher.decrypt(run.client_state),
                        cipher.decrypt(run.dialog_state),
                        cipher.decrypt(run.approval_state),
                        run.resume_transaction_fetch,
                        run.approval_decoupled,
                    ),
                    mapping.bank_account_iban,
                    run.start_date,
                    run.end_date,
                    tan,
                )
                self.accept_result(db, run, mapping, result)
            except UpstreamError as exc:
                self.finish(run, "failed", str(exc))
            except InvalidToken:
                self.finish(
                    run,
                    "failed",
                    "The saved approval could not be restored. Start a new sync.",
                )
        view = self.view(run)
        db.commit()
        return view

    def accept_result(
        self,
        db: Session,
        run: Run,
        mapping: Mapping,
        result: list[Transaction] | Approval,
    ) -> None:
        if isinstance(result, Approval):
            cipher = self.settings.cipher
            run.status = "tan_required"
            run.challenge_text = result.challenge_text
            run.client_state = cipher.encrypt(result.client_state)
            run.dialog_state = cipher.encrypt(result.dialog_state)
            run.approval_state = cipher.encrypt(result.approval_state)
            run.resume_transaction_fetch = result.resume_transaction_fetch
            run.approval_decoupled = result.decoupled
            return
        if result:
            self.lock_actual(db)
            run.imported, run.updated = self.actual.import_transactions(
                mapping.actual_budget_id,
                mapping.actual_account_id,
                result,
                self.decrypt(mapping.budget_encryption_password),
            )
        self.finish(run, "completed")

    def credentials(self, conn: Connection) -> BankCredentials:
        return BankCredentials(conn.user_id, self.decrypt(conn.pin), conn.customer_id)
