import copy
import io
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.channels.feishu.engine import DeliveryError, Engine, report_attachment_name
from src.channels.feishu.followups import MENU, MENU_GROUPS
from src.channels.feishu.protocol import ChannelConfig, card, normalize
from src.channels.feishu.state import key
from src.storage import Store
from test_platform_integration import platform_settings
from test_semantic_governance import governance_app
from test_database_core import isolated_postgres

CONFIG = ChannelConfig("test-app", frozenset({"tenant"}), frozenset({"group-a"}))
PG = pytest.mark.skipif(
    os.getenv("DS_TEST_POSTGRES") != "1",
    reason="Requires disposable PostgreSQL database",
)


def payload(mid, text, *, sender="ou_alice", group=False, parent=None):
    return {
        "header": {
            "app_id": CONFIG.app,
            "tenant_key": "tenant",
            "event_type": "im.message.receive_v1",
        },
        "event": {
            "sender": {"sender_type": "user", "sender_id": {"open_id": sender}},
            "message": {
                "message_id": mid,
                "chat_type": "group" if group else "p2p",
                "chat_id": "group-a" if group else "p2p-" + sender,
                "parent_id": parent,
                "mentions": [{"id": {"open_id": "ou_bot"}, "key": "@_user_1"}]
                if group
                else [],
                "message_type": "text",
                "content": json.dumps({"text": text}),
            },
        },
    }


def menu_payload(event_id, menu, sender="ou_alice"):
    return {
        "schema": "2.0",
        "header": {"app_id": CONFIG.app, "tenant_key": "tenant", "event_id": event_id,
                   "event_type": "application.bot.menu_v6"},
        "event": {"operator": {"operator_id": {"open_id": sender}}, "event_key": menu},
    }


def callback(mid, token, *, choices=None, sender="ou_alice"):
    return {
        "schema": "2.0",
        "header": {"app_id": CONFIG.app, "tenant_key": "tenant", "event_type": "card.action.trigger"},
        "event": {"operator": {"open_id": sender}, "context": {"open_message_id": mid, "open_chat_id": "p2p-" + sender},
                  "action": {"value": {"ds_action": token}, "form_value": {"choices": choices} if choices is not None else {}}},
    }


def card_action(wire, mid, label):
    def find(elements):
        for el in elements:
            if el["tag"] == "button" and el["text"]["content"] == label:
                return (el["behaviors"][0]["value"] if "behaviors" in el else el["value"])["ds_action"]
            nested = find(el.get("elements", el.get("columns", el.get("actions", []))))
            if nested:
                return nested
        return None

    body = wire.messages[mid.removeprefix("om_")][3]
    return find(body.get("body", body)["elements"])


class FakeIM:
    def __init__(self):
        self.messages = {}
        self.files = {}
        self.once = False

    def send(self, target, direct, kind, body, ident):
        self.messages.setdefault(ident, (target, direct, kind, body))
        if self.once:
            self.once = False
            raise TimeoutError("simulated lost acknowledgement")
        return "om_" + ident

    def update(self, mid, body):
        ident = mid.removeprefix("om_")
        target, direct, *_ = self.messages[ident]
        self.messages[ident] = (target, direct, "interactive", body)

    def upload(self, path, name):
        self.files[name + str(len(self.files))] = path.read_bytes()
        return "file-" + str(len(self.files))

    @contextmanager
    def download(self, mid, file_key, limit):
        yield io.BytesIO(b"amount,month\n10,jan\n20,feb\n30,mar\n")


def test_report_card_puts_download_before_wrapping_followups():
    for rich in (True, False):
        result = card("报告已生成", "文件将在本对话送达。", rich=rich,
                      primary_action=("领取报告附件", "download"),
                      followups=[("查看「销售额」的计算口径", "evidence"), ("缩小排名范围", "rank")])
        elements = result.get("body", result)["elements"]
        primary = elements[1] if rich else elements[1]["actions"][0]
        assert primary["text"]["content"] == "领取报告附件"
        assert primary["type"] == "primary"
        if rich:
            options = next(element for element in elements if element["tag"] == "column_set")
            assert options["flex_mode"] == "flow"
            assert all(col["elements"][0]["width"] == "default" for col in options["columns"])


def test_attachment_name_preserves_content_title_and_format():
    assert report_attachment_name("各州成交额", ".html", 2) == "各州成交额 - V2.html"
    assert report_attachment_name("墨西哥/各厂\n订单？", ".xlsx") == "墨西哥 各厂 订单？.xlsx"
    assert report_attachment_name("CON.数据", ".html") == "报告 CON.数据.html"
    name = report_attachment_name("营收" * 200, ".html", 12)
    assert name.endswith(" - V12.html") and len(name.encode("utf-8")) <= 172


def test_native_menu_routes_actions_shown_on_the_grouped_card():
    for name, actions in MENU_GROUPS:
        for label, event_key in actions:
            assert event_key in MENU
            event = normalize(menu_payload("menu_" + event_key, event_key), CONFIG, "ou_bot")
            assert event["menu"] == event_key
        section = card("快捷菜单", "选一项继续当前会话。", rich=True, menu_groups=[(name, actions)])
        elements = section["body"]["elements"]
        assert elements[-2]["text"]["content"] == name
        assert [col["elements"][0]["text"]["content"] for col in elements[-1]["columns"]] == [a[0] for a in actions]


def test_ingress_rules_and_sdk_envelope():
    original = payload("om_1", "@_user_1 分析订单", group=True)
    result = normalize(original, CONFIG, "ou_bot")
    assert result["text"] == "分析订单" and result["group"]
    for parent, field, value in [
        ("header", "tenant_key", "foreign"),
        ("header", "app_id", "other"),
        ("message", "mentions", []),
        ("message", "chat_id", "other-group"),
        ("sender", "sender_type", "app"),
    ]:
        data = copy.deepcopy(original)
        (data["header"] if parent == "header" else data["event"][parent])[field] = value
        assert normalize(data, CONFIG, "ou_bot") is None
    event = payload("om_b", "绑定 AB12CD34AB12CD34")
    cmd = normalize(event, CONFIG, "ou_bot")
    assert cmd["kind"] == "bind" and "AB12" not in repr(cmd)
    assert CONFIG.link("s") is None
    assert (
        ChannelConfig("a", frozenset(), base_url="https://127.0.0.1").link("s") is None
    )


def test_official_ws_sdk_routes_messages_and_card_callbacks():
    pytest.importorskip("lark_oapi")
    from src.channels.feishu.__main__ import sdk_handler
    from unittest.mock import Mock

    book = Mock()
    dispatcher = sdk_handler(book, CONFIG, "ou_bot")
    wire = payload("om_sdk", "@_user_1 数据分析", group=True)
    wire["schema"] = "2.0"
    dispatcher._do_without_validation(json.dumps(wire).encode())
    event = book.receive.call_args.args[0]
    assert event["text"] == "数据分析" and event["group"]
    wire["header"]["event_type"] = "card.action.trigger"
    wire["event"] = {
        "context": {"open_chat_id": "chat", "open_message_id": "om_card"},
        "operator": {"open_id": "ou_alice"},
        "action": {"value": {"ds_action": "a" * 32}},
    }
    dispatcher._do_without_validation(json.dumps(wire).encode())
    assert book.receive.call_args.args[0]["kind"] == "action"
    dispatcher._do_without_validation(json.dumps(menu_payload("e_menu", "ds_recent")).encode())
    assert book.receive.call_args.args[0]["menu"] == "ds_recent"
    book.reset_mock()
    wire["header"]["event_type"] = "im.chat.access_event.bot_p2p_chat_entered_v1"
    wire["event"] = {}
    dispatcher._do_without_validation(json.dumps(wire).encode())
    book.receive.assert_not_called()


@pytest.fixture
def pilot(platform_settings):
    settings = platform_settings.model_copy(
        update={"api_key": SecretStr(""), "auto_source_router_model_enabled": False}
    )
    store = Store(settings)
    (store.root / "KB" / "winequality-white.csv").write_text(
        "pH;quality\n3.0;5\n3.4;6\n", encoding="utf8"
    )
    (store.root / "KB" / "winequality-red.csv").write_text("pH;quality\n3.5;5\n3.7;7\n", encoding="utf8")
    (store.root / "KB" / "revenue.csv").write_text(
        "amount,month\n10,jan\n20,feb\n30,mar\n", encoding="utf8"
    )
    store.refresh_kb()
    with store.platform.connection() as conn:
        conn.execute("INSERT INTO ds_platform.memberships VALUES ('a','bob','analyst')")
    from src.api import create_app

    app = create_app(settings)
    wire = FakeIM()
    engine = Engine(store, CONFIG, wire)
    engine.book.heartbeat(CONFIG.app, True)
    with TestClient(app) as web:
        assert web.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "test-password-1234"},
        ).is_success
        base = "/api/v1/channels/feishu/binding"
        code = web.post(base + "/code").json()["code"]
        accept(engine, payload("om_bind", "绑定 " + code))
        assert web.get(base).json()["pending"]
        assert web.post(base + "/confirm").json()["bound"]
        yield engine, web, settings, wire


def accept(engine, wire):
    event = normalize(wire, CONFIG, "ou_bot")
    engine.book.receive(event)
    engine.cycle()
    return engine.book.get("in", event["id"])


def complete(engine, event, settings, runner=None):
    from src.jobs import execute_task

    execute_task(event["task"], settings, runner)
    fresh = engine.book.get("in", event["id"])
    engine.watch(fresh)
    engine.cycle()
    task = engine.store.get_task(event["task"])
    assert task["status"] == "succeeded", task.get("error")
    return task


@PG
def test_scalar_duplicate_restart_private_acl_and_group(pilot):
    engine, web, settings, wire = pilot
    question = payload("om_mean", "白葡萄酒的平均pH值是多少？", group=True)
    event = normalize(question, CONFIG, "ou_bot")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: engine.book.receive(event), range(10)))
    engine.cycle()
    row = engine.book.get("in", event["id"])
    engine = Engine(Store(settings), CONFIG, wire)
    result = complete(engine, row, settings)
    assert "3.2" in result["final_response"]
    assert len([t for t in engine.store.list_tasks() if t["kind"] == "message"]) == 1
    group_reply = next(
        (body for target, direct, kind, body in wire.messages.values()
         if target == "om_mean" and not direct and "3.2" in str(body)), None)
    assert group_reply is not None
    assert '<at id="ou_alice"></at>' in str(group_reply)
    assert all(
        not (target == "ou_alice" and direct and "3.2" in str(body))
        for target, direct, kind, body in wire.messages.values()
    )
    assert web.get("/api/v1/sessions/" + row["session"]).is_success
    assert web.post(
        "/api/v1/auth/login", json={"username": "bob", "password": "test-password-1234"}
    ).is_success
    assert web.post("/api/v1/auth/workspace", json={"workspace_id": "a"}).is_success
    assert all(
        s["session_id"] != row["session"]
        for s in web.get("/api/v1/sessions").json()["items"]
    )
    for path in [
        "sessions/" + row["session"],
        "tasks/" + row["task"],
        "tasks/" + row["task"] + "/events",
        "tasks/" + row["task"] + "/stream",
    ]:
        assert web.get("/api/v1/" + path).status_code == 404


@PG
def test_file_report_and_quoted_revision(pilot, monkeypatch):
    engine, web, settings, wire = pilot
    file = payload("om_file", "")
    file["event"]["message"].update(
        message_type="file",
        content=json.dumps({"file_name": "uploaded.csv", "file_key": "f"}),
    )
    saved = accept(engine, file)
    files = engine.store.list_files(saved["session"], include_kb=False)
    assert [f["name"] for f in files] == ["uploaded.csv"]

    def report_runner(task, store, event, cancelled):
        from src.data import DataService
        from src.reporting import ReportService

        base = task.constraints.get("report_revision", {}).get("base_report_id")
        analyses = task.analysis_ids
        if not base:
            task.file_ids = [files[0]["file_id"]]
            analyses = [
                DataService(store)
                .analyze(
                    task,
                    files[0]["file_id"],
                    "aggregate",
                    aggregations={"amount": "mean"},
                )
                .analysis_id
            ]
        result = ReportService(store).generate(
            task,
            analyses,
            "销售修订" if base else "销售报告",
            formats=["html"],
            base_report_id=base,
        )
        return dict(result.model_dump(), final_response="平均销售额为 20。")

    row = accept(engine, payload("om_report", "生成销售报告"))
    v1 = complete(engine, row, settings, report_runner)["result"]["report_ids"][0]
    item = engine.book.get("out", key(row["id"], "report-" + v1, "private"))
    assert item["state"] == "done"
    assert next(iter(wire.files)).startswith("销售报告 - V1.html")
    first = engine.store.resolve_artifact(v1).read_bytes()
    second = accept(
        engine, payload("om_edit", "只修改报告标题", parent=item["message_id"])
    )
    assert (
        engine.store.get_task(second["task"])["spec"]["constraints"]["report_revision"][
            "base_report_id"
        ]
        == v1
    )
    v2 = complete(engine, second, settings, report_runner)["result"]["report_ids"][0]
    assert (
        v1 != v2
        and engine.store.resolve_artifact(v1).read_bytes() == first
        and len(wire.files) == 2
    )
    versions = web.get("/api/v1/sessions/" + row["session"]).json()["report_versions"]
    assert {v["number"] for v in versions} == {1, 2}

    token = card_action(wire, row["card"], "领取报告附件")
    messages = len(wire.messages)
    with monkeypatch.context() as blocked:
        def permission_denied(*_):
            raise DeliveryError(99991672)
        blocked.setattr(wire, "upload", permission_denied)
        failed = accept(engine, callback(row["card"], token))
        engine.cycle()
        out = engine.book.get("out", key(failed["id"], "report-" + v1, "private"))
        assert out["attachment_error"] == "99991672"
        assert "附件上传权限未生效" in str(wire.messages[out["id"]][3])
    assert len(wire.messages) == messages + 1
    assert accept(engine, callback(row["card"], token))["id"] == failed["id"]
    latest = accept(engine, payload("om_claim_latest", "领取报告"))
    assert latest["task"] == second["task"]
    assert wire.messages[key(latest["id"], "report-" + v2, "private")][2] == "file"
    quoted = accept(engine, payload("om_claim_v1", "领取报告", parent=item["message_id"]))
    received = wire.messages[key(quoted["id"], "report-" + v1, "private")]
    assert quoted["task"] == row["task"] and received[2] == "file"
    assert list(wire.files.values())[-1] == first
    assert list(wire.files)[-1].startswith("销售报告 - V1.html")

    row = accept(engine, payload("om_revoked", "白葡萄酒的平均pH值"))
    from src.jobs import execute_task

    execute_task(row["task"], settings)
    engine.watch(engine.book.get("in", row["id"]))
    assert web.post("/api/v1/channels/feishu/binding/unbind").is_success
    engine.cycle()
    assert (
        engine.book.get("out", key(row["id"], "final", "private"))["state"] == "revoked"
    )


@PG
def test_delivery_timeout_uses_same_uuid_without_recomputing(pilot):
    engine, web, settings, wire = pilot
    event = normalize(payload("om_timeout", "白葡萄酒的平均pH值"), CONFIG, "ou_bot")
    engine.book.receive(event)
    initial = engine.book.get("in", event["id"])
    engine.dispatch(initial)
    row = engine.book.get("in", event["id"])
    wire.once = True
    complete(engine, row, settings)
    ident = key(row["id"], "final", "private")
    out = engine.book.get("out", ident)
    assert out["state"] == "ready" and out["attempts"] == 1
    restarted = Engine(Store(settings), CONFIG, wire)
    restarted.deliver(out)
    assert restarted.book.get("out", ident)["state"] == "done"
    assert (
        ident in wire.messages
        and len([t for t in engine.store.list_tasks() if t["kind"] == "message"]) == 1
    )
    out.update(attempted=time.time() - 3700, state="ready")
    restarted.deliver(out)
    assert restarted.book.get("out", ident)["state"] == "review"


@PG
def test_private_progress_updates_one_card_with_execution_and_result(pilot, monkeypatch):
    engine, _, settings, wire = pilot
    monkeypatch.setattr("src.channels.feishu.progress.worker_status", lambda _: {"ready": False})
    row = accept(engine, payload("om_progress", "白葡萄酒的平均pH值"))
    mid = row["card"]
    card_key = mid.removeprefix("om_")
    assert "等待执行服务恢复" in str(wire.messages[card_key][3])
    assert "✓ 分析数据" not in str(wire.messages[card_key][3])

    engine.store.update_task(row["task"], status="running", stage="analysis")
    engine.store.add_event(row["task"], "running", "Worker started")
    engine.store.add_event(row["task"], "source_resolved", "internal fixture diagnostic")
    row.update(progress_at=0, next_at=0)
    engine.book.put("in", row["id"], row)
    engine.cycle()
    active = str(wire.messages[card_key][3])
    assert "✓ 确认数据来源" in active and "● 分析数据 · 进行中" in active
    assert "internal fixture diagnostic" not in active

    complete(engine, row, settings)
    result = str(wire.messages[card_key][3])
    assert "3.200" in result and "✓ 返回结果" in result
    assert "✓ 生成报告" not in result
    final = engine.book.get("out", key(row["id"], "final", "private"))
    assert final["state"] == "done" and final["message_id"] == mid
    assert len([message for message in wire.messages.values() if message[0] == "om_progress"]) == 1


@PG
def test_followups_menu_feedback_and_revoked_binding(pilot):
    engine, web, settings, wire = pilot
    menu = accept(engine, menu_payload("menu_overview", "ds_overview"))
    menu_mid = menu["card"]
    assert card_action(wire, menu_mid, "使用 winequality-white.csv")
    assert accept(engine, menu_payload("menu_overview", "ds_overview"))["card"] == menu_mid
    first = accept(engine, payload("om_mean_for_followup", "白葡萄酒的平均 pH 是多少？"))
    assert first["session"] == menu["session"]
    mid = first["card"]
    complete(engine, first, settings)
    result = wire.messages[mid.removeprefix("om_")][3]
    assert result["schema"] == "2.0"
    assert "相关数据" in str(result) and "接着问" in str(result)
    shortcut = card_action(wire, mid, "快捷菜单")
    assert shortcut
    opened = accept(engine, callback(mid, shortcut))
    assert opened["session"] == first["session"] and not opened.get("task")
    help_action = card_action(wire, opened["card"], "使用帮助")
    assert help_action
    selected_help = accept(engine, callback(opened["card"], help_action))
    assert "可直接提问" in str(wire.messages[selected_help["card"].removeprefix("om_")][3])
    typed_menu = accept(engine, payload("om_typed_menu", "菜单"))
    assert not typed_menu.get("task") and card_action(wire, typed_menu["card"], "用上次结果出报告")
    distribution = card_action(wire, mid, "白葡萄酒 pH 的中位数和四分位数是多少？")
    contrast = card_action(wire, mid, "红、白葡萄酒的平均 pH 相差多少？")
    evidence = card_action(wire, mid, "查看「pH」的计算口径")
    useful = card_action(wire, mid, "有用")
    assert all((distribution, contrast, evidence, useful))
    wrong = accept(engine, callback(menu_mid, distribution))
    assert not wrong.get("task")
    child = accept(engine, callback(mid, distribution))
    assert child["session"] == first["session"] and child["task"] != first["task"]
    assert accept(engine, callback(mid, distribution))["task"] == child["task"]
    assert "第一四分位数为 3.100" in complete(engine, child, settings)["final_response"]
    compare = accept(engine, callback(mid, contrast))
    assert "高 0.400" in complete(engine, compare, settings)["final_response"]
    explain = accept(engine, callback(mid, evidence))
    assert "样本等权" in complete(engine, explain, settings)["final_response"]
    report_menu = accept(engine, menu_payload("menu_report_latest", "ds_report_latest"))
    render = card_action(wire, report_menu["card"], "生成 HTML 报告")
    reused = accept(engine, callback(report_menu["card"], render))
    original = engine.store.get_task(compare["task"])["result"]["analysis_ids"]
    assert engine.store.get_task(reused["task"])["spec"]["analysis_ids"] == original
    accept(engine, callback(mid, useful))
    assert engine.book.get("feedback", key(first["binding_id"], first["task"]))["rating"] == "useful"
    recent = accept(engine, menu_payload("menu_recent", "ds_recent"))
    assert "中位数和四分位数" in str(wire.messages[recent["card"].removeprefix("om_")][3])
    report_card = child["card"]
    report = card_action(wire, report_card, "生成「pH」HTML 报告")
    assert web.post("/api/v1/channels/feishu/binding/unbind").is_success
    denied = accept(engine, callback(report_card, report))
    assert not denied.get("task")


@PG
def test_olist_result_filter_executes_only_selected_customer_states(governance_app):
    app, password, _ = governance_app
    store = app.state.store
    wire = FakeIM()
    engine = Engine(store, CONFIG, wire)
    engine.book.heartbeat(CONFIG.app, True)
    with TestClient(app) as web:
        assert web.post("/api/v1/auth/login", json={"username": "admin", "password": password}).is_success
        base = "/api/v1/channels/feishu/binding"
        code = web.post(base + "/code").json()["code"]
        accept(engine, payload("om_db_bind", "绑定 " + code))
        assert web.post(base + "/confirm").json()["bound"]
        row = accept(engine, payload("om_state_report", "生成2017年Olist各客户州商品成交额Top3报告"))
        complete(engine, row, store.settings)
        mid = row["card"]
        token = card_action(wire, mid, "查询所选项")
        assert token
        options = engine.book.get("action", token)["options"]
        assert set(options.values()) == {"SP", "RJ", "MG"}
        denied = accept(engine, callback(mid, token, choices=["opt_99"]))
        assert not denied.get("task")
        selected = [option for option, state in options.items() if state != "MG"]
        child = accept(engine, callback(mid, token, choices=selected))
        assert accept(engine, callback(mid, token, choices=list(reversed(selected))))["task"] == child["task"]
        task = complete(engine, child, store.settings)
        assert task["spec"]["constraints"]["semantic_request"]["query"]["customer_states"] == ["RJ", "SP"]
        assert "SP · " in task["final_response"] and "RJ · " in task["final_response"]
        assert "MG" not in task["final_response"]


def test_result_card_can_render_verified_chart_images():
    for rich in (True, False):
        result = card("分析完成", "图表如下。", rich=rich,
                      charts=[{"img_key": "img_1", "alt": "区域合计"}])
        elements = result.get("body", result)["elements"]
        image = next(element for element in elements if element["tag"] == "img")
        assert image["img_key"] == "img_1"
        assert image["alt"]["content"] == "区域合计"


def test_engine_chart_images_uploads_png_and_caches_key():
    from types import SimpleNamespace
    from src.channels.feishu.engine import Engine

    class Book:
        def __init__(self):
            self.records = {}

        def put(self, kind, ident, value):
            self.records[(kind, ident)] = value

    class Store:
        def get_analysis(self, aid, session):
            return SimpleNamespace(chart_ids=["chart_1", "chart_svg_1"])

        def get_artifact(self, cid):
            if cid == "chart_1":
                return SimpleNamespace(session_id="s", task_id="t", kind="chart",
                                       relative_path="charts/a.png", name="区域合计.png")
            return SimpleNamespace(session_id="s", task_id="t", kind="chart_svg",
                                   relative_path="charts/a.svg", name="区域合计.svg")

        def resolve_artifact(self, cid):
            from pathlib import Path
            return Path(__file__)

    class Transport:
        def __init__(self):
            self.calls = []

        def upload_image(self, path, name):
            self.calls.append(name)
            return "img_1"

    engine = Engine.__new__(Engine)
    engine.store, engine.transport, engine.book = Store(), Transport(), Book()
    out = {"id": "out_1"}
    images = engine.chart_images({"session": "s"}, out, {"task_id": "t", "result": {"analysis_ids": ["a1"]}})
    assert images == [{"img_key": "img_1", "alt": "区域合计.png"}]
    assert engine.transport.calls == ["区域合计.png"]
    assert out["image_keys"] == {"chart_1": "img_1"}


def test_group_destination_modes():
    from types import SimpleNamespace
    import time
    from src.channels.feishu.engine import Engine

    engine = Engine.__new__(Engine)
    engine.config = ChannelConfig(
        "app", frozenset({"tenant"}), frozenset({"group-a"}),
        group_reply_mode="group", group_progress="long",
        group_reports=False, group_progress_delay_seconds=8)
    fresh = {"group": True, "received": time.time()}
    old = {"group": True, "received": time.time() - 10}
    assert engine.group_destination(fresh, "final") == "group"
    assert engine.group_destination(fresh, "report") == "private"
    assert engine.group_destination(fresh, "progress") is None
    assert engine.group_destination(old, "progress") == "group"
    engine.config = ChannelConfig(
        "app", frozenset({"tenant"}), frozenset({"group-a"}),
        group_reply_mode="private")
    assert engine.group_destination(old, "final") == "private"
    engine.config = ChannelConfig(
        "app", frozenset({"tenant"}), frozenset({"group-a"}),
        group_reply_mode="group_all", group_reports=False)
    assert engine.group_destination(old, "report") == "group"


def test_card_mention_uses_open_id():
    for rich in (True, False):
        result = card("分析完成", "答案", rich=rich, mention="ou_alice")
        elements = result.get("body", result)["elements"]
        rendered = str(elements)
        assert '<at id="ou_alice"></at>' in rendered


def test_group_discovery_accepts_unknown_group_and_records_chat_only():
    from unittest.mock import Mock
    from src.channels.feishu.engine import Engine

    discovery = ChannelConfig("test-app", frozenset({"tenant"}), frozenset(),
                              group_discovery=True)
    wire = payload("om_discover", "@_user_1 你好", group=True)
    wire["event"]["message"]["chat_id"] = "oc_new_group"
    event = normalize(wire, discovery, "ou_bot")
    assert event and event["group"] and event["chat"] == "oc_new_group"
    engine = Engine.__new__(Engine)
    engine.config, engine.book = discovery, Mock()
    assert engine.allowed(event)
    engine.dispatch(event)
    engine.book.put.assert_any_call(
        "discovery", key("test-app", "tenant", "oc_new_group"),
        {**engine.book.put.call_args_list[0].args[2]})
    engine.book.stage.assert_called_once()
    assert engine.book.stage.call_args.kwargs["destination"] == "group"
