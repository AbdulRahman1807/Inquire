"""CRUD, RBAC, and encryption tests for /ai/providers."""

import uuid


def _payload(**overrides):
    payload = {
        "name": f"provider-{uuid.uuid4().hex[:10]}",
        "provider_type": "openai_compatible",
        "base_url": "http://127.0.0.1:9",
        "model": "gpt-4.1",
        "api_key": "sk-test-secret",
        "is_active": True,
    }
    payload.update(overrides)
    return payload


class TestCreate:
    def test_create_returns_201_with_expected_shape(self, client, providers_user, auth_header):
        response = client.post("/ai/providers", json=_payload(), headers=auth_header(providers_user))

        assert response.status_code == 201
        body = response.json()
        assert body["provider_type"] == "openai_compatible"
        assert body["model"] == "gpt-4.1"
        assert body["is_active"] is True
        assert "id" in body and "created_at" in body and "updated_at" in body

    def test_api_key_never_appears_in_response(self, client, providers_user, auth_header):
        response = client.post("/ai/providers", json=_payload(), headers=auth_header(providers_user))

        body = response.json()
        assert "api_key" not in body
        assert "encrypted_api_key" not in body
        assert "sk-test-secret" not in response.text

    def test_api_key_is_encrypted_at_rest(self, client, providers_user, auth_header, db_session):
        from app.core.encryption import decrypt
        from app.models.llm_provider import LLMProvider

        provider_id = client.post(
            "/ai/providers", json=_payload(api_key="the-real-secret"), headers=auth_header(providers_user)
        ).json()["id"]

        row = db_session.get(LLMProvider, uuid.UUID(provider_id))

        assert row.encrypted_api_key != "the-real-secret"
        assert "the-real-secret" not in row.encrypted_api_key
        assert decrypt(row.encrypted_api_key) == "the-real-secret"

    def test_provider_without_api_key_is_allowed(self, client, providers_user, auth_header):
        """Local providers (Ollama, LM Studio, etc.) don't need an API key."""
        response = client.post(
            "/ai/providers", json=_payload(api_key=None), headers=auth_header(providers_user)
        )
        assert response.status_code == 201

    def test_duplicate_name_is_conflict(self, client, providers_user, auth_header):
        payload = _payload(name="duplicate-provider")
        client.post("/ai/providers", json=payload, headers=auth_header(providers_user))

        response = client.post("/ai/providers", json=payload, headers=auth_header(providers_user))

        assert response.status_code == 409

    def test_missing_required_field_is_422(self, client, providers_user, auth_header):
        payload = _payload()
        del payload["model"]

        response = client.post("/ai/providers", json=payload, headers=auth_header(providers_user))

        assert response.status_code == 422

    def test_invalid_provider_type_is_422(self, client, providers_user, auth_header):
        response = client.post(
            "/ai/providers", json=_payload(provider_type="not-a-real-provider"), headers=auth_header(providers_user)
        )
        assert response.status_code == 422


class TestList:
    def test_list_includes_created_providers(self, client, providers_user, auth_header):
        client.post("/ai/providers", json=_payload(name="listed-provider"), headers=auth_header(providers_user))

        response = client.get("/ai/providers", headers=auth_header(providers_user))

        assert response.status_code == 200
        names = [p["name"] for p in response.json()]
        assert "listed-provider" in names


class TestUpdate:
    def test_rename_and_toggle_active(self, client, providers_user, auth_header):
        provider_id = client.post(
            "/ai/providers", json=_payload(), headers=auth_header(providers_user)
        ).json()["id"]

        response = client.patch(
            f"/ai/providers/{provider_id}",
            json={"name": "renamed-provider", "is_active": False},
            headers=auth_header(providers_user),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["name"] == "renamed-provider"
        assert body["is_active"] is False

    def test_update_api_key_never_leaks(self, client, providers_user, auth_header):
        provider_id = client.post(
            "/ai/providers", json=_payload(), headers=auth_header(providers_user)
        ).json()["id"]

        response = client.patch(
            f"/ai/providers/{provider_id}",
            json={"api_key": "new-super-secret"},
            headers=auth_header(providers_user),
        )

        assert response.status_code == 200
        assert "new-super-secret" not in response.text
        assert "api_key" not in response.json()

    def test_update_to_existing_name_is_conflict(self, client, providers_user, auth_header):
        client.post("/ai/providers", json=_payload(name="taken-name"), headers=auth_header(providers_user))
        other = client.post(
            "/ai/providers", json=_payload(name="original-name"), headers=auth_header(providers_user)
        ).json()

        response = client.patch(
            f"/ai/providers/{other['id']}", json={"name": "taken-name"}, headers=auth_header(providers_user)
        )

        assert response.status_code == 409

    def test_update_nonexistent_is_404(self, client, providers_user, auth_header):
        response = client.patch(
            f"/ai/providers/{uuid.uuid4()}", json={"name": "whatever"}, headers=auth_header(providers_user)
        )
        assert response.status_code == 404

    def test_provider_type_is_immutable(self, client, providers_user, auth_header):
        """LLMProviderUpdate has no provider_type field -- switching requires delete+recreate."""
        provider_id = client.post(
            "/ai/providers", json=_payload(provider_type="openai_compatible"), headers=auth_header(providers_user)
        ).json()["id"]

        response = client.patch(
            f"/ai/providers/{provider_id}",
            json={"provider_type": "anthropic"},
            headers=auth_header(providers_user),
        )

        assert response.status_code == 200
        assert response.json()["provider_type"] == "openai_compatible"


class TestDelete:
    def test_delete_then_list_omits_it(self, client, providers_user, auth_header):
        provider_id = client.post(
            "/ai/providers", json=_payload(name="to-be-deleted"), headers=auth_header(providers_user)
        ).json()["id"]

        delete_resp = client.delete(f"/ai/providers/{provider_id}", headers=auth_header(providers_user))
        assert delete_resp.status_code == 204

        names = [p["name"] for p in client.get("/ai/providers", headers=auth_header(providers_user)).json()]
        assert "to-be-deleted" not in names

    def test_delete_nonexistent_is_404(self, client, providers_user, auth_header):
        response = client.delete(f"/ai/providers/{uuid.uuid4()}", headers=auth_header(providers_user))
        assert response.status_code == 404


class TestPermissions:
    """ai:providers:read and ai:providers:write are distinct permissions."""

    def test_powerless_user_cannot_create(self, client, powerless_user, auth_header):
        response = client.post("/ai/providers", json=_payload(), headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_powerless_user_cannot_list(self, client, powerless_user, auth_header):
        response = client.get("/ai/providers", headers=auth_header(powerless_user))
        assert response.status_code == 403

    def test_unauthenticated_request_is_401(self, client):
        response = client.get("/ai/providers")
        assert response.status_code == 401

    def test_read_only_user_cannot_create(self, client, make_role, make_user, auth_header):
        read_only_role = make_role(permission_codes=["ai:providers:read"])
        read_only_user = make_user(roles=[read_only_role])

        response = client.post("/ai/providers", json=_payload(), headers=auth_header(read_only_user))
        assert response.status_code == 403

    def test_read_only_user_can_list(self, client, make_role, make_user, auth_header):
        read_only_role = make_role(permission_codes=["ai:providers:read"])
        read_only_user = make_user(roles=[read_only_role])

        response = client.get("/ai/providers", headers=auth_header(read_only_user))
        assert response.status_code == 200

    def test_write_only_user_cannot_list(self, client, make_role, make_user, auth_header):
        write_only_role = make_role(permission_codes=["ai:providers:write"])
        write_only_user = make_user(roles=[write_only_role])

        response = client.get("/ai/providers", headers=auth_header(write_only_user))
        assert response.status_code == 403
