import json

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlmodel import Session

from app.actual import Actual
from app.contracts import Approval, Transaction
from app.main import create_app
from app.models import Connection, Mapping, Run, now

ALICE = {"X-Auth-Request-Preferred-Username": "alice"}
BOB = {"X-Auth-Request-Preferred-Username": "bob"}
SERVICE = {"Authorization": "Bearer test-service"}
APPROVAL = Approval("Approve in Consorsbank", b"private", b"dialog", b"approval", False)


class Bank:
    def __init__(self):
        self.checks = {}
        self.logins = []

    def start(self, credentials, iban, start_date, end_date):
        assert credentials.pin == f"{credentials.user_id}-pin"
        self.logins.append((credentials.user_id, iban))
        self.checks[credentials.user_id] = 0
        return APPROVAL

    def resume(self, credentials, approval, iban, start_date, end_date, tan=""):
        assert approval == APPROVAL
        self.checks[credentials.user_id] += 1
        if self.checks[credentials.user_id] == 1:
            return APPROVAL
        return [
            Transaction("2026-01-02", -1234, "Example", "bank-ref", "card purchase")
        ]


def test_users_can_select_all_budgets_and_keep_separate_connections(
    migrated,
):
    app = create_app(migrated)
    bank = Bank()
    imported = set()

    def actual_call(request):
        assert request.headers["X-API-Key"] == "shared-api-key"
        path = request.url.path
        if path == "/v1/budgets":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "groupId": "alice-budget",
                            "name": "Alice Budget",
                            "encryptKeyId": "alice-key",
                        },
                        {"groupId": "alice-budget", "name": "Alice Budget"},
                        {
                            "groupId": "bob-budget",
                            "name": "Bob Budget",
                            "encryptKeyId": "bob-key",
                        },
                    ]
                },
            )
        _, _, _, budget, *_ = path.split("/")
        user = budget.removesuffix("-budget")
        assert request.headers.get("budget-encryption-password")
        if request.headers["budget-encryption-password"] != f"{user}-password":
            return httpx.Response(400, json={"message": "Incorrect password"})
        if path.endswith("/accounts"):
            return httpx.Response(
                200, json={"data": [{"id": f"{user}-card", "name": "Credit card"}]}
            )
        assert (
            path
            == f"/v1/budgets/{user}-budget/accounts/{user}-card/transactions/import"
        )
        (transaction,) = json.loads(request.content)["transactions"]
        assert transaction["account"] == f"{user}-card"
        assert transaction["cleared"] and transaction["amount"] == -1234
        assert transaction["imported_id"] == "bank-ref"
        key = (budget, transaction["imported_id"])
        added = [] if key in imported else [transaction["imported_id"]]
        imported.add(key)
        return httpx.Response(200, json={"data": {"added": added, "updated": []}})

    def configure(client, user, iban, headers):
        result = client.post(
            "/api/connections",
            headers=headers,
            json={
                "name": user.title(),
                "user_id": user,
                "pin": f"{user}-pin",
            },
        )
        assert result.status_code == 201, result.text
        conn = result.json()["id"]
        path = f"/api/connections/{conn}/mappings"
        result = client.post(
            path,
            headers=headers,
            json={
                "bank_account_iban": iban,
                "actual_budget_id": f"{user}-budget",
                "actual_account_id": f"{user}-card",
                "password": f"{user}-password",
            },
        )
        assert result.status_code == 201, result.text
        return conn, result.json()["id"]

    def finish(client, run_id, headers, added):
        first = client.post(f"/api/runs/{run_id}/check", headers=headers)
        assert first.json()["status"] == "tan_required"
        final = client.post(f"/api/runs/{run_id}/check", headers=headers)
        assert final.json()["status"] == "completed"
        assert final.json()["imported"] == added

    with (
        TestClient(app) as client,
        httpx.Client(
            base_url="http://actual.invalid/v1/",
            headers={"X-API-Key": "shared-api-key"},
            transport=httpx.MockTransport(actual_call),
        ) as actual,
    ):
        app.state.services.bank = bank
        app.state.services.actual = Actual(actual)
        assert client.get("/health/ready").status_code == 200
        assert client.get("/api/dashboard").status_code == 401
        assert client.get("/api/budgets").status_code == 401
        for headers in (ALICE, BOB):
            assert [
                item["id"]
                for item in client.get("/api/budgets", headers=headers).json()
            ] == ["alice-budget", "bob-budget"]
        a_conn, a_map = configure(client, "alice", "DE" + "1" * 20, ALICE)
        b_conn, b_map = configure(client, "bob", "DE" + "2" * 20, BOB)
        dashboard = client.get("/api/dashboard", headers=BOB)
        assert [connection["id"] for connection in dashboard.json()["connections"]] == [
            b_conn
        ]
        assert "bob-pin" not in dashboard.text and "bob-password" not in dashboard.text
        assert (
            client.delete(f"/api/connections/{a_conn}", headers=BOB).status_code == 404
        )
        locked = client.post(
            "/api/budgets/accounts",
            headers=BOB,
            json={"actual_budget_id": "alice-budget"},
        )
        assert locked.json()["detail"] == "Enter this budget's encryption password."
        for password, status in (("bob-password", 502), ("alice-password", 200)):
            assert (
                client.post(
                    "/api/budgets/accounts",
                    headers=BOB,
                    json={"actual_budget_id": "alice-budget", "password": password},
                ).status_code
                == status
            )
        assert (
            client.post(
                f"/api/budgets/accounts?connection_id={a_conn}&mapping_id={a_map}",
                headers=BOB,
                json={"actual_budget_id": "bob-budget"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/connections",
                headers={**ALICE, "Origin": "https://other.example"},
                json={},
            ).status_code
            == 403
        )
        with Session(app.state.engine) as db:
            assert db.get(Connection, a_conn).pin != "alice-pin"
            assert db.get(Mapping, b_map).budget_encryption_password != "bob-password"

        assert client.post("/internal/api/imports/sync-all/").status_code == 401
        assert (
            client.post(
                "/internal/api/imports/sync-all/?start_date=bad", headers=SERVICE
            ).status_code
            == 400
        )
        batch = client.post(
            "/internal/api/imports/sync-all/",
            headers=SERVICE,
            data={"start_date": "2026-01-01"},
        ).json()["results"]
        runs = {entry["mapping_id"]: entry["session_id"] for entry in batch}
        assert len(runs) == 2 and all(runs.values())
        start_path = f"/api/connections/{a_conn}/mappings/{a_map}/sync"
        assert client.post(start_path, headers=ALICE, json={}).status_code == 409
        assert (
            client.post(f"/api/runs/{runs[a_map]}/check", headers=BOB).status_code
            == 404
        )
        with Session(app.state.engine) as db:
            assert db.get(Run, runs[a_map]).client_state != b"private"
        finish(client, runs[b_map], BOB, added=1)
        finish(client, runs[a_map], ALICE, added=1)
        with Session(app.state.engine) as db:
            assert db.get(Run, runs[a_map]).client_state is None
        repeated = client.post(start_path, headers=ALICE, json={}).json()
        finish(client, repeated["id"], ALICE, added=0)
        assert bank.logins == [
            ("alice", "DE" + "1" * 20),
            ("bob", "DE" + "2" * 20),
            ("alice", "DE" + "1" * 20),
        ]
        assert imported == {("alice-budget", "bank-ref"), ("bob-budget", "bank-ref")}


def test_startup_migrates_before_readiness(database):
    app = create_app(database)
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200
        with app.state.engine.begin() as connection:
            connection.execute(text("DELETE FROM alembic_version"))
        assert client.get("/health/ready").status_code == 503


def test_internal_sync_requires_explicit_opt_in_without_service_token(database):
    path = "/internal/api/imports/sync-all/"
    database.service_token = SecretStr("")
    with TestClient(create_app(database)) as client:
        assert client.post(path).status_code == 401

    database.allow_unauthenticated_internal_sync = True
    with TestClient(create_app(database)) as client:
        assert client.post(path).json() == {"results": []}
        assert client.get("/api/dashboard").status_code == 401

    database.service_token = SecretStr("test-service")
    with TestClient(create_app(database)) as client:
        assert client.post(path).status_code == 401
        assert client.post(path, headers=SERVICE).json() == {"results": []}


def test_expired_run_can_restart(migrated):
    app = create_app(migrated)
    with TestClient(app) as client:
        app.state.services.bank = Bank()
        with Session(app.state.engine) as db:
            conn = Connection(
                owner="alice",
                user_id="alice",
                name="Card",
                pin=app.state.services.encrypt("alice-pin"),
            )
            db.add(conn)
            db.flush()
            card = Mapping(
                connection_id=conn.id,
                bank_account_iban="DE" + "1" * 20,
                actual_budget_id="alice-budget",
                actual_account_id="card",
            )
            db.add(card)
            db.flush()
            run = Run(
                mapping_id=card.id,
                start_date=now().date(),
                status="tan_required",
                client_state=b"old",
            )
            db.add(run)
            db.flush()
            connection_id, mapping_id, run_id = conn.id, card.id, run.id
            db.execute(
                text("UPDATE sync_runs SET started_at = started_at - INTERVAL '1 hour'")
            )
            db.commit()
        assert (
            client.get(f"/api/runs/{run_id}", headers=ALICE).json()["status"]
            == "expired"
        )
        response = client.post(
            f"/api/connections/{connection_id}/mappings/{mapping_id}/sync",
            headers=ALICE,
            json={},
        )
        assert response.json()["status"] == "tan_required"
        with Session(app.state.engine) as db:
            assert db.get(Run, run_id).client_state is None


def test_actual_requests_for_different_budgets_are_serialized(migrated):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    app = create_app(migrated)
    alice_inside = Event()
    release_alice = Event()
    bob_inside = Event()

    def actual_call(request):
        if request.url.path == "/v1/budgets":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"groupId": "alice-budget", "name": "Alice Budget"},
                        {"groupId": "bob-budget", "name": "Bob Budget"},
                    ]
                },
            )
        if request.url.path.endswith("/alice-budget/accounts"):
            alice_inside.set()
            assert release_alice.wait(timeout=8)
        else:
            bob_inside.set()
        return httpx.Response(200, json={"data": []})

    with (
        TestClient(app) as client,
        httpx.Client(
            base_url="http://actual.invalid/v1/",
            transport=httpx.MockTransport(actual_call),
        ) as actual,
        ThreadPoolExecutor(2) as pool,
    ):
        app.state.services.actual = Actual(actual)
        alice = pool.submit(
            client.post,
            "/api/budgets/accounts",
            headers=ALICE,
            json={"actual_budget_id": "alice-budget"},
        )
        try:
            assert alice_inside.wait(timeout=5)
            bob = pool.submit(
                client.post,
                "/api/budgets/accounts",
                headers=BOB,
                json={"actual_budget_id": "bob-budget"},
            )
            deadline = monotonic() + 5
            with Session(app.state.engine) as db:
                waiting = False
                while (
                    not waiting and not bob_inside.is_set() and monotonic() < deadline
                ):
                    waiting = bool(
                        db.execute(
                            text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_locks
                            WHERE locktype = 'advisory' AND NOT granted AND database = (
                                SELECT oid FROM pg_database WHERE datname = current_database()
                            )
                        )
                    """)
                        ).scalar_one()
                    )
                    if not waiting:
                        sleep(0.01)
            assert waiting and not bob_inside.is_set()
        finally:
            release_alice.set()
        assert alice.result(timeout=5).status_code == 200
        assert bob.result(timeout=5).status_code == 200
        assert bob_inside.is_set()


def test_discovery_accepts_typed_tan(migrated):
    app = create_app(migrated)
    typed = Approval("Enter TAN", b"private", b"dialog", b"approval", True, False)

    class TypedBank:
        def discover(self, credentials, approval, tan):
            if approval is None:
                return typed
            assert approval == typed
            assert tan == "123456789"
            return [{"id": "DE" + "1" * 20, "name": "Card"}]

    with TestClient(app) as client:
        app.state.services.bank = TypedBank()
        response = client.post(
            "/api/connections",
            headers=ALICE,
            json={"name": "Bank", "user_id": "alice", "pin": "pin"},
        )
        path = f"/api/connections/{response.json()['id']}/bank-accounts"
        response = client.post(path, headers=ALICE, json={})
        assert response.json()["decoupled"] is False
        token = response.json()["token"]
        assert (
            client.post(
                path, headers=BOB, json={"token": token, "tan": "123456789"}
            ).status_code
            == 404
        )
        assert (
            client.post(path, headers=ALICE, json={"token": token}).status_code == 422
        )
        response = client.post(
            path, headers=ALICE, json={"token": token, "tan": "123456789"}
        )
        assert response.json()["accounts"][0]["name"] == "Card"
