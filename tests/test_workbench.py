import json
from streamlit.testing.v1 import AppTest
import agent.model_client as model
import agent.core as core
from tests.test_agent import Offline, path, final
from tests.test_state import inputs


def workbench():
    return AppTest.from_file("../app.py",default_timeout=20).run()


def test_offline(monkeypatch):
    monkeypatch.setattr(model,"configured",lambda:False)
    ui = workbench()
    ui.text_area[0].set_value("A区新用户，询价10000人").run()
    ui.button[0].click().run()
    assert "预算" in ui.warning[-1].value
    ui.text_area[0].set_value("预算5000元").run()
    ui.button[0].click().run()
    assert ui.button[2].disabled and not ui.exception
    ui.sidebar.radio[0].set_value("业务规则库").run()
    assert not ui.exception
    ui.sidebar.radio[0].set_value("策略工作台").run()
    assert json.loads(ui.text_area[1].value)["budget_cap"]==5000


def test_mock_ui(monkeypatch,tmp_path):
    monkeypatch.setattr(model,"configured",lambda:True)
    monkeypatch.setattr(model,"Client",lambda:None)
    real_run = core.Run

    def mock_run(state, client):
        steps,ids = path(state)
        return real_run(state,Offline(steps+[final(rid=ids[0])]),tmp_path)

    monkeypatch.setattr(core,"Run",mock_run)
    ui = workbench()
    ui.text_area[1].set_value(json.dumps(inputs)).run()
    ui.button[2].click().run()
    assert not ui.exception and ui.session_state["active"].status=="pending_review"
    ui.text_input[0].set_value("test")
    ui.button[3].click().run()
    assert not ui.exception and ui.session_state["active"].status=="approved"
    ui.text_area[1].set_value(json.dumps(inputs | {"region":"B"})).run()
    assert "active" not in ui.session_state

