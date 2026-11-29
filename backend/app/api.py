import base64
import json
from collections.abc import Iterator
from hmac import compare_digest
from typing import Annotated, Any, cast
from urllib.parse import parse_qs

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy import func
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, col, select

from app.contracts import Approval
from app.models import Connection, Mapping, Run
from app.schemas import (
    BudgetUnlock,
    ConnectionInput,
    ConnectionView,
    Dashboard,
    DateRange,
    MappingInput,
    MappingView,
    Option,
    RunView,
    ScheduledResult,
    ScheduledResults,
)
from app.sync import RequestError, Services


def services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


def database(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


App = Annotated[Services, Depends(services)]
DB = Annotated[Session, Depends(database)]


def current_user(request: Request, app: App) -> str:
    user = app.settings.dev_user or request.headers.get(
        "X-Auth-Request-Preferred-Username", ""
    )
    if not user.strip():
        raise RequestError(401, "Sign in to continue.")
    if request.method in {"POST", "PUT", "DELETE"}:
        origin = request.headers.get("Origin")
        if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
            origin and origin != app.settings.base_url.rstrip("/")
        ):
            raise RequestError(403, "Request origin is not allowed.")
    return user


User = Annotated[str, Depends(current_user)]
router = APIRouter(prefix="/api")
internal = APIRouter(prefix="/internal/api")


def connection(
    db: Session, owner: str, connection_id: int, *, lock: bool = False
) -> Connection:
    query = select(Connection).where(
        Connection.id == connection_id, Connection.owner == owner
    )
    if lock:
        query = query.with_for_update(nowait=True).execution_options(
            populate_existing=True
        )
    try:
        conn = db.exec(query).one_or_none()
    except OperationalError as exc:
        if getattr(exc.orig, "sqlstate", None) != "55P03":
            raise
        raise RequestError(409, "This connection is busy. Try again shortly.") from exc
    if conn is None:
        raise RequestError(404, "Connection not found.")
    return conn


def mapping(db: Session, conn: Connection, mapping_id: int) -> Mapping:
    item = db.exec(
        select(Mapping)
        .where(Mapping.id == mapping_id, Mapping.connection_id == conn.id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if item is None:
        raise RequestError(404, "Card mapping not found.")
    return item


def mapping_for_run(
    db: Session, owner: str, run_id: int, *, lock: bool = False
) -> tuple[Connection, Mapping, Run]:
    location = db.exec(
        select(Mapping.connection_id, Run.mapping_id)
        .join(Run, col(Run.mapping_id) == col(Mapping.id))
        .join(Connection, col(Connection.id) == col(Mapping.connection_id))
        .where(Run.id == run_id, Connection.owner == owner)
    ).one_or_none()
    if location is None:
        raise RequestError(404, "Sync run not found.")
    conn = connection(db, owner, location[0], lock=lock)
    card = mapping(db, conn, location[1])
    run = db.get(Run, run_id, populate_existing=True)
    if run is None:
        raise RequestError(404, "Sync run not found.")
    return conn, card, run


def mapping_view(db: Session, app: Services, card: Mapping) -> MappingView:
    assert card.id is not None
    last = db.exec(
        select(Run)
        .where(Run.mapping_id == card.id)
        .order_by(col(Run.id).desc())
        .limit(1)
    ).first()
    return MappingView(
        id=card.id,
        bank_account_iban=card.bank_account_iban,
        actual_budget_id=card.actual_budget_id,
        actual_budget_name=card.actual_budget_name,
        actual_account_id=card.actual_account_id,
        actual_account_name=card.actual_account_name,
        has_encryption_password=bool(card.budget_encryption_password),
        last_run=app.view(last) if last else None,
    )


def connection_view(db: Session, app: Services, conn: Connection) -> ConnectionView:
    assert conn.id is not None
    cards = db.exec(
        select(Mapping)
        .where(Mapping.connection_id == conn.id)
        .order_by(col(Mapping.id))
    ).all()
    return ConnectionView(
        id=conn.id,
        name=conn.name,
        user_id=conn.user_id,
        customer_id=conn.customer_id,
        has_pin=bool(conn.pin),
        mappings=[mapping_view(db, app, card) for card in cards],
    )


@router.get("/dashboard")
def dashboard(db: DB, app: App, user: User) -> Dashboard:
    rows = db.exec(
        select(Connection).where(Connection.owner == user).order_by(col(Connection.id))
    ).all()
    return Dashboard(
        username=user, connections=[connection_view(db, app, row) for row in rows]
    )


@router.post("/connections", status_code=201)
def create_connection(
    body: ConnectionInput, db: DB, app: App, user: User
) -> ConnectionView:
    if body.pin is None:
        raise RequestError(422, "Enter your Consorsbank login PIN.")
    conn = Connection(
        owner=user,
        name=body.name,
        user_id=body.user_id,
        customer_id=body.customer_id,
        pin=app.encrypt(body.pin.get_secret_value()),
    )
    db.add(conn)
    db.commit()
    return connection_view(db, app, conn)


@router.put("/connections/{connection_id}")
def change_connection(
    connection_id: int, body: ConnectionInput, db: DB, app: App, user: User
) -> ConnectionView:
    conn = connection(db, user, connection_id, lock=True)
    app.require_idle(db, conn)
    conn.name = body.name
    conn.user_id = body.user_id
    conn.customer_id = body.customer_id
    if body.pin is not None:
        conn.pin = app.encrypt(body.pin.get_secret_value())
    db.commit()
    return connection_view(db, app, conn)


@router.delete("/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: int, db: DB, app: App, user: User) -> Response:
    conn = connection(db, user, connection_id, lock=True)
    app.require_idle(db, conn)
    db.delete(conn)
    db.commit()
    return Response(status_code=204)


@router.get("/budgets")
def list_budgets(db: DB, app: App, user: User) -> list[Option]:
    app.lock_actual(db)
    return [
        Option(id=budget.id, name=budget.name)
        for budget in app.actual.budgets().values()
    ]


class DiscoveryInput(BaseModel):
    token: str | None = None
    tan: str = ""


@router.post("/connections/{connection_id}/bank-accounts")
def discover_bank_accounts(
    connection_id: int, body: DiscoveryInput, db: DB, app: App, user: User
) -> dict[str, Any]:
    conn = connection(db, user, connection_id, lock=True)
    app.lock_login(db, conn)
    app.require_idle(db, conn, all_for_login=True)
    approval = None
    if body.token:
        try:
            data = json.loads(
                app.settings.cipher.decrypt(
                    body.token.encode(),
                    ttl=app.settings.tan_session_timeout_minutes * 60,
                )
            )
            if (
                data["owner"] != user
                or data["connection"] != connection_id
                or data["login"] != conn.user_id
            ):
                raise ValueError()
            approval = Approval(
                data["challenge"],
                base64.b64decode(data["client"]),
                base64.b64decode(data["dialog"]),
                base64.b64decode(data["approval"]),
                data["fetch"],
                data["decoupled"],
            )
        except (InvalidToken, ValueError, KeyError, TypeError):
            raise RequestError(
                400, "Approval expired or is invalid. Load bank accounts again."
            )
    if approval and not approval.decoupled and not body.tan.strip():
        raise RequestError(422, "Enter the TAN from your Consorsbank app.")
    result = app.bank.discover(app.credentials(conn), approval, body.tan.strip())
    if isinstance(result, Approval):
        data = {
            "owner": user,
            "connection": connection_id,
            "login": conn.user_id,
            "challenge": result.challenge_text,
            "client": base64.b64encode(result.client_state).decode(),
            "dialog": base64.b64encode(result.dialog_state).decode(),
            "approval": base64.b64encode(result.approval_state).decode(),
            "fetch": result.resume_transaction_fetch,
            "decoupled": result.decoupled,
        }
        return {
            "accounts": None,
            "challenge": result.challenge_text,
            "token": app.settings.cipher.encrypt(json.dumps(data).encode()).decode(),
            "decoupled": result.decoupled,
        }
    return {"accounts": result, "challenge": "", "token": None}


def budget_password(app: Services, body: BudgetUnlock, card: Mapping | None) -> str:
    if body.password is not None:
        return body.password.get_secret_value()
    if card and card.actual_budget_id == body.actual_budget_id:
        return app.decrypt(card.budget_encryption_password)
    return ""


@router.post("/budgets/accounts")
def list_accounts(
    body: BudgetUnlock,
    db: DB,
    app: App,
    user: User,
    connection_id: int | None = None,
    mapping_id: int | None = None,
) -> list[Option]:
    card = None
    if connection_id is not None and mapping_id is not None:
        card = mapping(db, connection(db, user, connection_id), mapping_id)
    app.lock_actual(db)
    budget = app.actual.budgets().get(body.actual_budget_id)
    if budget is None:
        raise RequestError(404, "Actual budget not found.")
    accounts = app.actual.accounts(budget, budget_password(app, body, card))
    return [Option(id=key, name=name) for key, name in accounts.items()]


def save_mapping(
    body: MappingInput,
    db: Session,
    app: Services,
    conn: Connection,
    card: Mapping | None = None,
) -> MappingView:
    app.require_idle(db, conn)
    password = budget_password(app, body, card)
    app.lock_actual(db)
    budget = app.actual.budgets().get(body.actual_budget_id)
    if budget is None:
        raise RequestError(422, "This budget is unavailable in Actual.")
    account_name = app.actual.accounts(budget, password).get(body.actual_account_id)
    if account_name is None:
        raise RequestError(422, "Choose an account in the selected budget.")
    assert conn.id is not None
    if card is None:
        card = Mapping(
            connection_id=conn.id,
            bank_account_iban=body.bank_account_iban,
            actual_budget_id=body.actual_budget_id,
            actual_account_id=body.actual_account_id,
        )
        db.add(card)
    card.bank_account_iban = body.bank_account_iban
    card.actual_budget_id = body.actual_budget_id
    card.actual_budget_name = budget.name[:255]
    card.actual_account_id = body.actual_account_id
    card.actual_account_name = account_name[:255]
    card.budget_encryption_password = app.encrypt(password)
    db.commit()
    return mapping_view(db, app, card)


@router.post("/connections/{connection_id}/mappings", status_code=201)
def create_mapping(
    connection_id: int, body: MappingInput, db: DB, app: App, user: User
) -> MappingView:
    return save_mapping(body, db, app, connection(db, user, connection_id, lock=True))


@router.put("/connections/{connection_id}/mappings/{mapping_id}")
def change_mapping(
    connection_id: int,
    mapping_id: int,
    body: MappingInput,
    db: DB,
    app: App,
    user: User,
) -> MappingView:
    conn = connection(db, user, connection_id, lock=True)
    return save_mapping(body, db, app, conn, mapping(db, conn, mapping_id))


@router.delete("/connections/{connection_id}/mappings/{mapping_id}", status_code=204)
def delete_mapping(
    connection_id: int, mapping_id: int, db: DB, app: App, user: User
) -> Response:
    conn = connection(db, user, connection_id, lock=True)
    app.require_idle(db, conn)
    db.delete(mapping(db, conn, mapping_id))
    db.commit()
    return Response(status_code=204)


@router.post("/connections/{connection_id}/mappings/{mapping_id}/sync")
def start_sync(
    connection_id: int, mapping_id: int, dates: DateRange, db: DB, app: App, user: User
) -> RunView:
    conn = connection(db, user, connection_id, lock=True)
    return app.start(db, conn, mapping(db, conn, mapping_id), dates)


@router.get("/runs/{run_id}")
def read_run(run_id: int, db: DB, app: App, user: User) -> RunView:
    _, _, run = mapping_for_run(db, user, run_id)
    return app.view(run)


@router.post("/runs/{run_id}/check")
def check_approval(
    run_id: int, db: DB, app: App, user: User, body: DiscoveryInput | None = None
) -> RunView:
    conn, card, run = mapping_for_run(db, user, run_id, lock=True)
    return app.resume(db, conn, card, run, body.tan.strip() if body else "")


@router.post("/runs/{run_id}/cancel")
def cancel_approval(run_id: int, db: DB, app: App, user: User) -> RunView:
    _, _, run = mapping_for_run(db, user, run_id, lock=True)
    if run.status == "tan_required":
        view = app.view(run)
        if view.status == "expired":
            app.finish(run, "expired", view.error)
        else:
            app.finish(run, "cancelled")
        db.commit()
    return app.view(run)


def check_service(request: Request, app: App) -> None:
    token = app.settings.service_token.get_secret_value()
    if not token and app.settings.allow_unauthenticated_internal_sync:
        return
    if not token or not compare_digest(
        request.headers.get("Authorization", "").encode(), f"Bearer {token}".encode()
    ):
        raise RequestError(401, "Service authentication required.")


async def scheduled_dates(request: Request) -> DateRange:
    start = request.query_params.get("start_date")
    if not start and request.headers.get("Content-Type", "").startswith(
        "application/x-www-form-urlencoded"
    ):
        data = parse_qs((await request.body()).decode(errors="replace"))
        start = next(iter(data.get("start_date", [])), None)
    try:
        return DateRange.model_validate({"start_date": start or None})
    except ValidationError as exc:
        raise RequestError(400, "Invalid start_date format. Use YYYY-MM-DD.") from exc


@internal.post("/imports/sync-all/", dependencies=[Depends(check_service)])
def sync_all(
    dates: Annotated[DateRange, Depends(scheduled_dates)], db: DB, app: App
) -> ScheduledResults:
    last_start = (
        select(func.max(col(Run.started_at)))
        .where(Run.mapping_id == Mapping.id)
        .scalar_subquery()
    )
    targets = db.exec(
        select(Connection.owner, Mapping.connection_id, col(Mapping.id))
        .join(Connection, col(Connection.id) == col(Mapping.connection_id))
        .order_by(last_start.asc().nulls_first(), col(Mapping.id))
    ).all()
    # Snapshot the IDs and release the read transaction before doing upstream work.
    db.rollback()
    results = []
    for owner, connection_id, mapping_id in targets:
        assert mapping_id is not None
        try:
            conn = connection(db, owner, connection_id, lock=True)
            run = app.start(db, conn, mapping(db, conn, mapping_id), dates)
            results.append(
                ScheduledResult(
                    mapping_id=mapping_id,
                    status=run.status,
                    imported=run.imported,
                    session_id=run.id if run.status == "tan_required" else None,
                    error=run.error or None,
                )
            )
        except RequestError as exc:
            db.rollback()
            results.append(
                ScheduledResult(
                    mapping_id=mapping_id,
                    status="busy" if exc.status == 409 else "failed",
                    error=str(exc),
                )
            )
    return ScheduledResults(results=results)
