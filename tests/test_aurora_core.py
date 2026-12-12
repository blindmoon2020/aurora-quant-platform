import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.risk_engine import (
    align_risk_with_psych_profile,
    build_correlation_matrix,
    compute_portfolio_var,
    evaluate_behavioral_guard,
)


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_endpoint(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"


def test_zero_trust_blocks_unverified_client(client: TestClient):
    res = client.get("/api/v3/portfolio/data")
    assert res.status_code == 403


def test_psych_lock_persists_without_force_override(client: TestClient):
    first = client.post(
        "/api/v3/auth/verify-psych",
        json={"risk_score": 4, "client_name": "کاربر تست", "force_override": False},
    )
    assert first.status_code == 200
    assert first.json()["locked"] is True
    assert first.json()["profile"] == "Ultra-Conservative"

    second = client.post(
        "/api/v3/auth/verify-psych",
        json={"risk_score": 12, "client_name": "کاربر تست", "force_override": False},
    )
    assert second.status_code == 200
    assert second.json()["profile"] == "Ultra-Conservative"


def test_capital_update_risk_report_and_execution_readiness(client: TestClient):
    client.post(
        "/api/v3/auth/verify-psych",
        json={"risk_score": 8, "client_name": "مشتری نهادی", "force_override": True},
    )
    cap_res = client.post(
        "/api/v3/portfolio/update-capital",
        json={"new_aav": 100000.0, "currency": "USD", "client_name": "مشتری نهادی"},
    )
    assert cap_res.status_code == 200
    assert cap_res.json()["active_aav"] == 100000.0

    risk_res = client.get("/api/v3/portfolio/risk-report", params={"client_name": "مشتری نهادی"})
    assert risk_res.status_code == 200
    risk_json = risk_res.json()
    assert risk_json["risk_metrics"]["daily_loss_cap_amount"] == 3000.0
    assert risk_json["risk_metrics"]["max_loss_stress_amount"] == 8000.0

    ready_res = client.get("/api/v3/execution/readiness", params={"client_name": "مشتری نهادی"})
    assert ready_res.status_code == 200
    ready_json = ready_res.json()
    assert ready_json["security_controls"]["psych_locked"] is True
    assert ready_json["security_controls"]["withdrawal_blocked_by_policy"] is True


def test_linked_account_masking_and_audit_log(client: TestClient):
    client.post(
        "/api/v3/auth/verify-psych",
        json={"risk_score": 7, "client_name": "کاربر امنیتی", "force_override": True},
    )
    acc_res = client.post(
        "/api/v3/security/accounts",
        json={
            "client_name": "کاربر امنیتی",
            "provider_name": "TopChange",
            "account_label": "حساب اصلی",
            "raw_iban": "IR7201200000000099883256",
            "two_fa_enabled": True,
            "anti_phishing_enabled": True,
        },
    )
    assert acc_res.status_code == 200
    masked = acc_res.json()["account"]["masked_iban"]
    assert masked.endswith("3256")
    assert "0120000000009988" not in masked

    logs_res = client.get("/api/v3/security/audit-logs", params={"client_name": "کاربر امنیتی"})
    assert logs_res.status_code == 200
    assert len(logs_res.json()["logs"]) >= 2


def test_risk_engine_calculations_and_behavioral_guard():
    matrix = build_correlation_matrix(["XAUUSD", "EURUSD", "BRENT", "WHEAT"])
    assert matrix["XAUUSD"]["XAUUSD"] == 1.0
    assert matrix["XAUUSD"]["EURUSD"] == -0.35

    var_val = compute_portfolio_var(50000.0, [0.5, 0.5], [0.01, 0.02], confidence_z=1.65)
    assert var_val > 0

    aligned = align_risk_with_psych_profile(5, 50000.0)
    assert aligned["risk_profile"] == "Ultra-Conservative"
    assert aligned["daily_loss_cap_amount"] == 1000.0

    guard = evaluate_behavioral_guard(6, 50000.0, current_daily_loss_pct=2.0)
    assert guard["cooling_off_triggered"] is True
    assert guard["status"] == "COOLING_OFF_ACTIVE"
