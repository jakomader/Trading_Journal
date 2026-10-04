"""T-Invest: сборка сделок из исполнений, синхронизация счёта (без сети — подменный API), MAE/MFE, дисциплина."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from app.services import market, tinvest
from tests.test_api import make_account, trade

UTC = timezone.utc


def mv(v: float, ccy: str = "rub") -> dict:
    units = int(v)
    return {"currency": ccy, "units": str(units), "nano": int(round((v - units) * 1e9))}


def op(id_, kind, at, uid=None, qty=0, price=0.0, payment=0.0, parent=None, ccy="rub"):
    item = {"id": id_, "type": kind, "date": at, "state": "OPERATION_STATE_EXECUTED", "payment": mv(payment, ccy)}
    if uid:
        item.update(instrumentUid=uid, quantity=str(qty), quantityDone=str(qty), price=mv(price, ccy))
    if parent:
        item["parentOperationId"] = parent
    return item


BUY, SELL, FEE = "OPERATION_TYPE_BUY", "OPERATION_TYPE_SELL", "OPERATION_TYPE_BROKER_FEE"
OPS = [
    # сделка до даты начала импорта — не попадает в журнал
    op("g1", BUY, "2026-09-20T07:00:00Z", "u-gazp", 5, 130, -650),
    op("g2", SELL, "2026-10-01T06:30:00Z", "u-gazp", 5, 135, 675),
    # SBER: вход двумя покупками, выход двумя продажами
    op("o1", BUY, "2026-10-01T07:00:00Z", "u-sber", 10, 300, -3000), op("f1", FEE, "2026-10-01T07:00:00Z", parent="o1", payment=-1.5),
    op("o2", BUY, "2026-10-01T07:30:00Z", "u-sber", 10, 310, -3100), op("f2", FEE, "2026-10-01T07:30:00Z", parent="o2", payment=-1.55),
    op("o3", SELL, "2026-10-01T08:00:00Z", "u-sber", 15, 320, 4800), op("f3", FEE, "2026-10-01T08:00:00Z", parent="o3", payment=-2.4),
    op("o4", SELL, "2026-10-01T09:00:00Z", "u-sber", 5, 330, 1650), op("f4", FEE, "2026-10-01T09:00:00Z", parent="o4", payment=-0.83),
    # SBER: шорт, частично закрыт — позиция открыта
    op("o5", SELL, "2026-10-01T10:00:00Z", "u-sber", 10, 340, 3400),
    op("o6", BUY, "2026-10-01T11:00:00Z", "u-sber", 4, 335, -1340),
    # фьючерс: цена в пунктах, стоимость пункта 13 ₽ (шаг 10 пунктов = 130 ₽), в деньгах платежа нет
    op("s1", BUY, "2026-10-02T07:00:00Z", "u-si", 2, 100000, 0), op("s2", SELL, "2026-10-02T08:00:00Z", "u-si", 2, 100500, 0),
    # вечный фьючерс СПБ: цена и сумма в долларах (59 × 1,5388 × 10 XRP), в справочнике шаг 0,0001 стоит 0,084 ₽
    op("x1", SELL, "2026-10-02T10:53:38Z", "u-xrp", 59, 1.5388, 907.89, ccy="usd"),
    op("x2", BUY, "2026-10-02T16:18:56Z", "u-xrp", 59, 1.5093, -890.49, ccy="usd"),
    # пополнения: одно новое, второе уже внесено вручную
    op("c1", "OPERATION_TYPE_INPUT", "2026-10-01T06:00:00Z", payment=50000),
    op("c2", "OPERATION_TYPE_INPUT", "2026-10-02T06:00:00Z", payment=10000),
]
INSTRUMENTS = {
    "u-sber": {"uid": "u-sber", "ticker": "SBER", "classCode": "TQBR", "figi": "BBG004730N88", "lot": 10,
               "currency": "rub", "instrumentType": "share", "name": "Сбер Банк"},
    "u-gazp": {"uid": "u-gazp", "ticker": "GAZP", "classCode": "TQBR", "lot": 10, "currency": "rub", "instrumentType": "share"},
    "u-si": {"uid": "u-si", "ticker": "RIZ6", "classCode": "SPBFUT", "lot": 1, "currency": "rub", "instrumentType": "futures"},
    "u-xrp": {"uid": "u-xrp", "ticker": "XRPUSDperpA", "classCode": "SPBDMFUT", "lot": 1, "currency": "rub", "instrumentType": "futures"},
}


def fake_api(ops=OPS, calls=None):
    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit(".", 1)[-1]
        body = json.loads(request.content or b"{}")
        if calls is not None:
            calls.append(method)
        if method == "UsersService/GetAccounts":
            return httpx.Response(200, json={"accounts": [{"id": "2000", "name": "Брокерский", "type": "ACCOUNT_TYPE_TINKOFF",
                                                           "status": "ACCOUNT_STATUS_OPEN", "openedDate": "2024-01-10T00:00:00Z"}]})
        if method == "OperationsService/GetOperationsByCursor":
            assert body["accountId"] == "2000"
            return httpx.Response(200, json={"hasNext": False, "nextCursor": "", "items": ops})
        if method == "InstrumentsService/GetInstrumentBy":
            return httpx.Response(200, json={"instrument": INSTRUMENTS[body["id"]]})
        if method == "InstrumentsService/FutureBy":
            if body["id"] == "u-xrp":
                return httpx.Response(200, json={"instrument": {"minPriceIncrement": {"units": "0", "nano": 100000},
                                                                "minPriceIncrementAmount": {"units": "0", "nano": 84000000}}})
            return httpx.Response(200, json={"instrument": {"minPriceIncrement": {"units": "10", "nano": 0},
                                                            "minPriceIncrementAmount": {"units": "130", "nano": 0}}})
        if method == "MarketDataService/GetCandles":
            return httpx.Response(200, json={"candles": [{"open": {"units": "100100"}, "high": {"units": "100600"},
                                                          "low": {"units": "99900"}, "close": {"units": "100200"},
                                                          "time": "2026-10-02T00:00:00Z"}]})
        if method == "MarketDataService/GetLastPrices":
            return httpx.Response(200, json={"lastPrices": [{"instrumentUid": "u-sber", "price": {"units": "338", "nano": 0},
                                                             "time": "2026-10-04T10:00:00.123456789Z"}]})
        return httpx.Response(404, json={"message": "unknown"})
    return httpx.MockTransport(handler)


@pytest.fixture
def api(client, monkeypatch):
    calls: list[str] = []
    real = tinvest.Client

    def make(token, transport=None, timeout=20.0):
        return real(token, transport=fake_api(calls=calls))

    monkeypatch.setattr(tinvest, "Client", make)
    from app.api import market as market_api
    monkeypatch.setattr(market_api.tinvest, "Client", make)
    r = client.put("/api/tinvest/token", json={"token": "t.secret-token-1234"})
    assert r.status_code == 200, r.text
    return calls


def test_round_trips():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    F = lambda i, m, q, p: tinvest.Fill(str(i), t0.replace(minute=m), "u", q, p, p)  # noqa: E731
    rts = tinvest.build_round_trips([F(1, 0, 2, 100), F(2, 1, 1, 103), F(3, 2, -3, 110), F(4, 3, -2, 120), F(5, 4, 3, 118)])
    assert [(x.direction, x.volume, x.closed) for x in rts] == [("long", 3, True), ("short", 2, True), ("long", 1, False)]
    assert rts[0].entry_price == pytest.approx(101) and rts[0].pnl == pytest.approx(27)
    assert rts[1].pnl == pytest.approx(4)  # шорт 120 → 118 на 2 шт.; излишек покупки открыл новый лонг


def test_token_and_accounts(client, api):
    s = client.get("/api/settings").json()
    assert not any("token" in k for k in s)  # токен не отдаётся в настройках
    st = client.get("/api/tinvest/status").json()
    assert st["has_token"] and st["token_hint"] == "…1234"
    assert client.get("/api/tinvest/accounts").json()[0]["id"] == "2000"


def test_sync_account(client, api):
    acc = make_account(client)
    # уже внесённые вручную: пополнение (через «Финансы» или вручную) и сделка SBER
    client.post(f"/api/accounts/{acc['id']}/cashflows", json={"at": "2026-10-02T12:00:00", "amount": 10000, "kind": "deposit"})
    entry_local = tinvest.to_local(datetime(2026, 10, 1, 7, 3, tzinfo=UTC))
    manual = trade(client, acc["id"], entry_local, 999, instrument="SBER", setup="Пробой", tags=["тренд"]).json()
    client.put(f"/api/accounts/{acc['id']}", json={"name": acc["name"], "initial_deposit": 100000,
                                                 "tinvest_account_id": "2000", "api_enabled": True, "sync_from": "2026-10-01"})
    r = client.post("/api/tinvest/sync", json={"account_id": acc["id"]})
    assert r.status_code == 200, r.text
    res = r.json()["results"][0]
    assert (res["trades_new"], res["trades_updated"], res["open"], res["cash_new"]) == (3, 1, 1, 1)

    items = {(t["instrument"]["symbol"], t["direction"]): t for t in client.get("/api/trades", params={"account_id": acc["id"]}).json()["items"]}
    assert len(items) == 4  # ручная сделка SBER связана с импортом, а не задублирована
    long_ = items[("SBER", "long")]
    assert long_["id"] == manual["id"] and long_["setup"] == "Пробой" and long_["tags"] == ["тренд"]
    assert long_["pnl"] == 350 and long_["commission"] == pytest.approx(6.28)
    assert long_["entry_price"] == 305 and long_["exit_price"] == 322.5 and long_["volume"] == 20
    assert long_["entry_at"] == tinvest.to_local(datetime(2026, 10, 1, 7, 0, tzinfo=UTC)).isoformat()
    assert items[("SBER", "short")]["status"] == "open" and items[("SBER", "short")]["volume"] == 10
    xrp = items[("XRPUSDPERPA", "short")]  # результат в долларах, как у брокера: (1,5388 − 1,5093) × 59 × 10
    assert xrp["currency"] == "USD" and xrp["pnl"] == pytest.approx(17.405, abs=0.006)
    assert xrp["instrument"]["point_value"] == pytest.approx(10)
    fut = items[("RIZ6", "long")]
    assert fut["pnl"] == pytest.approx(500 * 2 * 13) and fut["source"] == "tinvest"
    assert fut["instrument"]["point_value"] == 13

    flows = client.get(f"/api/accounts/{acc['id']}/cashflows").json()
    assert sorted(f["amount"] for f in flows) == [10000, 50000]

    # повторная синхронизация: ничего нового, поля журнала не тронуты
    res2 = client.post("/api/tinvest/sync", json={"account_id": acc["id"]}).json()["results"][0]
    assert (res2["trades_new"], res2["trades_updated"], res2["cash_new"]) == (0, 4, 0)
    again = client.get(f"/api/trades/{manual['id']}").json()
    assert again["setup"] == "Пробой" and again["pnl"] == 350

    # автосинхронизация не чаще раза в 5 минут
    assert client.post("/api/tinvest/sync", json={"auto": True}).json()["results"] == []


def test_live_prices_and_excursion(client, api, monkeypatch):
    acc = make_account(client)
    client.put(f"/api/accounts/{acc['id']}", json={"name": acc["name"], "initial_deposit": 100000,
                                                 "tinvest_account_id": "2000", "api_enabled": True, "sync_from": "2026-10-01"})
    client.post("/api/tinvest/sync", json={"account_id": acc["id"]})
    market._price_cache.clear()
    live = client.get("/api/market/live").json()
    short = next(x for x in live["items"] if x["price"] is not None)
    assert short["price"] == 338 and short["unrealized"] == pytest.approx((340 - 338) * 10)
    n = len(api)
    client.get("/api/market/live")
    assert api[n:].count("MarketDataService/GetLastPrices") == 0  # кэш 40 секунд

    cs = [market.Candle(0, 100, 104, 99, 103), market.Candle(60, 103, 110, 95, 108), market.Candle(120, 108, 120, 80, 90)]
    entry, exit_ = datetime.fromtimestamp(10, UTC), datetime.fromtimestamp(100, UTC)
    assert market.excursion(cs, entry, exit_, 100, "long", 60) == (5, 10)
    assert market.excursion(cs, entry, exit_, 100, "short", 60) == (10, 5)


def test_discipline_stats(client):
    acc = make_account(client)
    assert client.post("/api/tags", json={"name": "FOMO", "kind": "mistake"}).status_code == 201
    day = datetime(2026, 3, 2, 10)
    for i, (pnl, tags, cl) in enumerate([(1000, [], {"Стоп до входа": True}), (1000, [], None),
                                         (-500, ["FOMO"], {"Стоп до входа": False}), (100, ["FOMO"], None)]):
        r = trade(client, acc["id"], day.replace(hour=10 + i), pnl, tags=tags, checklist=cl, stop_loss=90, entry_price=100,
                  exit_price=110, exit_at=day.replace(hour=10 + i, minute=30).isoformat())
        assert r.status_code == 201, r.text
    from app import db
    from app.models import Trade
    with db.SessionLocal() as s:
        for t in s.query(Trade):
            t.mae, t.mfe = 5.0, 15.0
        s.commit()
    d = client.get("/api/stats/discipline", params={"account_id": acc["id"]}).json()
    fomo = d["mistakes"]["items"][0]
    assert fomo["tag"] == "FOMO" and fomo["trades"] == 2 and fomo["cost"] == pytest.approx((1000 - (-200)) * 2)
    assert d["checklist"]["trades"] == 2 and d["checklist"]["discipline"] == 0.5
    assert d["checklist"]["rules"][0]["rule"] == "Стоп до входа"
    ex = d["excursions"]
    assert ex["with_stop"] == 4 and ex["win_mae_r"] == 0.5 and ex["win_mfe_r"] == 1.5
    assert ex["capture"] == pytest.approx(10 / 15)


def test_exchange_by_class_code():
    from app.models import Instrument
    assert tinvest.exchange_for("SPBDMFUT") == "SPB" and tinvest.exchange_for("SPBXM") == "SPB"
    assert tinvest.exchange_for("SPBFUT") == "MOEX" and tinvest.exchange_for("TQBR") == "MOEX"
    perp = Instrument(symbol="NBISPERPA", exchange="MOEX", class_code="SPBDMFUT", tinvest_uid="u")
    assert not market.is_moex(perp) and market.tinvest_only(perp)  # вечный фьючерс СПБ — не искать на Мосбирже
    assert market.is_moex(Instrument(symbol="SBER", exchange="MOEX", class_code="TQBR"))


def test_deleted_trade_is_gone(client, api, tmp_path):
    import io
    from PIL import Image
    from app import config
    acc = make_account(client)
    client.put(f"/api/accounts/{acc['id']}", json={"name": acc["name"], "initial_deposit": 100000,
                                                 "tinvest_account_id": "2000", "api_enabled": True, "sync_from": "2026-10-01"})
    client.post("/api/tinvest/sync", json={"account_id": acc["id"]})
    trades = client.get("/api/trades", params={"account_id": acc["id"]}).json()["items"]
    victim = next(t for t in trades if t["instrument"]["symbol"] == "RIZ6")

    # картинка, вставленная в разбор (хранится без владельца), и бэкап, сделанный после появления сделки
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    up = client.post("/api/media/upload", files={"files": ("shot.png", buf.getvalue(), "image/png")}).json()[0]
    full = client.get(f"/api/trades/{victim['id']}").json()
    body = {k: full[k] for k in ("account_id", "entry_at", "exit_at", "direction", "currency", "risk_pct", "pnl", "commission", "status")}
    body.update(instrument_id=full["instrument"]["id"], review_html=f'<p><img src="{up["url"]}"></p>')
    assert client.put(f"/api/trades/{victim['id']}", json=body).status_code == 200
    path = config.MEDIA_DIR / up["url"].removeprefix("/media/")
    assert path.exists()
    assert client.post("/api/backup").status_code == 201

    r = client.delete(f"/api/trades/{victim['id']}")
    assert r.status_code == 200 and r.json()["backups"] == 1
    assert not path.exists()  # картинка разбора удалена с диска
    # следующая синхронизация не возвращает удалённую сделку
    res = client.post("/api/tinvest/sync", json={"account_id": acc["id"]}).json()["results"][0]
    assert res["trades_new"] == 0
    left = client.get("/api/trades", params={"account_id": acc["id"]}).json()["items"]
    assert all(t["instrument"]["symbol"] != "RIZ6" for t in left)


def test_delete_backup(client):
    name = client.post("/api/backup").json()["name"]
    assert client.delete(f"/api/backup/{name}").status_code == 204
    assert client.get("/api/backup").json() == []
    assert client.delete("/api/backup/journal.db").status_code == 404  # только файлы backup_* в папке бэкапов
