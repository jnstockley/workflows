from workflow_smoke import message


def test_message():
    assert message() == "workflow smoke test"
