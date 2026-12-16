from streamlit.testing.v1 import AppTest


def test_ui():
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    app.sidebar.radio[0].set_value("离线测算").run()
    assert not app.exception and not app.metric
    app.button[0].click().run()
    assert not app.exception
    assert [m.value for m in app.metric] == ["36", "7", "29"]
    assert app.button[0].disabled
    app.number_input[1].set_value(0.).run()
    assert not app.metric
    app.button[0].click().run()
    assert app.metric[1].value == "0"
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.sidebar.radio[0].set_value("离线测算").run()
    assert not app.exception and not app.metric and len(app.dataframe) == 1



