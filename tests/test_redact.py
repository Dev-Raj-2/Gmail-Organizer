import pytest

from gmail_organizer.gmail import Message
from gmail_organizer.redact import guess_names, redact_sender, redact_subject


@pytest.mark.parametrize(
    "subject, expected",
    [
        (
            "Here's your Airtel payment receipt! Rs 588.82",
            "Here's your Airtel payment receipt! [amount]",
        ),
        ("₹1,200 debited from a/c XX1234", "[amount] debited from a/c [number]"),
        ("Your OTP is 482913", "Your OTP is [number]"),
        ("A shipment from order #IN227504 is out", "A shipment from order #[number] is out"),
        ("Call +91 98765 43210 now", "Call [phone] now"),
        ("Mail jane@x.com or see https://x.com/a?b=1", "Mail [email] or see [link]"),
        ("Bill for 04030220678_wifi - December'26", "Bill for [number]_wifi - December'26"),
        ("Big sale! 50% off", "Big sale! 50% off"),
    ],
)
def test_redact_subject(subject, expected):
    assert redact_subject(subject) == expected


def test_redact_words_hide_longer_forms():
    out = redact_subject("Ravindra, Ravi, what did you think?", ["Ravi"])
    assert "Ravi" not in out and out.count("[redacted]") == 2
    assert redact_subject("Ravioli night", ["Ravi"]) == "[redacted] night"  # accepted trade-off


def test_redact_sender():
    assert redact_sender("noreply@swiggy.in", "Swiggy") == "Swiggy <noreply@swiggy.in>"
    assert redact_sender("ebill@airtel.com") == "ebill@airtel.com"
    assert redact_sender("jane.doe@gmail.com", "Jane Doe") == "[person]@gmail.com"
    assert redact_sender("") == "[unknown sender]"


def _m(subject, domain):
    return Message("1", "t", "", f"x@{domain}", subject, None)


def test_guess_names_needs_two_senders_and_skips_common_words():
    ms = [
        _m("Ananya, grab 50% off", "a.com"),
        _m("⭐ Ananya, what did you think?", "b.com"),
        _m("Hi Ravi, share your thoughts", "c.com"),
        _m("Reminder: starts soon", "a.com"),
        _m("Welcome, friend", "a.com"),
        _m("Welcome, friend", "b.com"),
    ]
    assert guess_names(ms) == {"Ananya"}  # Ravi only from one domain; Welcome is not a name


def test_is_person():
    from gmail_organizer.redact import is_person

    assert is_person("jane.doe@gmail.com")
    assert is_person("info.loveofindia@gmail.com") is False  # starts with a role word
    assert not is_person("googleplay-noreply@google.com")
    assert not is_person("store+45782466720@t.shopifyemail.com")
    assert not is_person("care@cashfreemail.com")
