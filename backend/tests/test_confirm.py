from agent.confirm import confirmation_reply


def test_yes_confirmation():
    assert confirmation_reply("yes") is True
    assert confirmation_reply("yes please") is True


def test_no_confirmation():
    assert confirmation_reply("no") is False
    assert confirmation_reply("no thanks") is False


def test_unclear_replies_are_not_confirmation():
    for message in ("ok", "yes 2", "yes but remove it"):
        assert confirmation_reply(message) is None


def test_hinglish_and_hindi_confirmation():
    assert confirmation_reply("haan") is True
    assert confirmation_reply("haan kar do") is True
    assert confirmation_reply("हाँ") is True
    assert confirmation_reply("हाँ कर दो।") is True
    assert confirmation_reply("nahi") is False
    assert confirmation_reply("नहीं चाहिए") is False
    assert confirmation_reply("mat karo") is False
    assert confirmation_reply("हाँ 2") is None
