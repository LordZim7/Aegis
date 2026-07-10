from aegis.interface import access


def test_explicit_flag_grants():
    assert access.has_write_permission("do it --allow-write")


def test_natural_full_permission_grants():
    """From a real session: 'you have my full permission to do so' must
    count as granting write, not just the canned '--allow-write'."""
    assert access.has_write_permission(
        "create a text file, you have my full permission to do so"
    )


def test_you_have_my_permission_grants():
    assert access.has_write_permission("you have my permission to write it")


def test_permission_question_does_not_grant():
    """'do you have permission?' is a question, not a grant."""
    assert not access.has_write_permission(
        "do you have permission to do that?"
    )


def test_ordinary_message_does_not_grant():
    assert not access.has_write_permission(
        "can you tell me about the weather"
    )


def test_question_about_permission_does_not_grant():
    assert not access.has_write_permission(
        "do you need permission for that?"
    )


def test_full_access_mode_always_allows():
    assert access.write_allowed("anything at all", "full_access")


def test_safe_mode_needs_a_phrase():
    assert not access.write_allowed("just do it", "safe")
    assert access.write_allowed(
        "go ahead and write it", "safe"
    )
