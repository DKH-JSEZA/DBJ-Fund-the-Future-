from app.services import whatsapp


def test_whatsapp_webhook_answers_from_faqs(client, monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda to, body: sent.append((to, body)) or True)
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "whatsapp_verify_token", "tok-123")
    r = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "tok-123",
                                                "hub.challenge": "42"})
    assert r.status_code == 200 and r.text == "42"
    assert client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "no"}).status_code == 403

    def msg(text):
        return {"entry": [{"changes": [{"value": {"messages": [
            {"from": "18765550123", "id": "wamid.1", "type": "text", "text": {"body": text}}]}}]}]}
    assert client.post("/webhooks/whatsapp", json=msg("hi")).json() == {"answered": 1}
    assert "DBJ Fund Finder" in sent[-1][1]
    client.post("/webhooks/whatsapp", json=msg("I don't have collateral. Can DBJ help?"))
    assert sent[-1][0] == "18765550123" and "Credit Enhancement" in sent[-1][1]
    client.post("/webhooks/whatsapp", json=msg("PERSON"))
    assert "officer will reply" in sent[-1][1]


def test_whatsapp_signature_checked_when_secret_set(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "whatsapp_app_secret", "s3cret")
    assert client.post("/webhooks/whatsapp", json={"entry": []}).status_code == 403
