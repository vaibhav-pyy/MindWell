"""The phrase screen that runs before any AI call."""
import pytest

from app.services.safety import screen


@pytest.mark.parametrize("text", [
    "I want to die",
    "i wanna die",
    "I do not want to live",
    "I don't wanna wake up",
    "I don’t want to be here anymore",
    "I wish I was dead",
    "i wish i were never born",
    "thinking about unaliving myself",
    "main mar jana chahta hoon",
    "jeene ka mann nahi karta",
])
def test_crisis_phrases(text):
    assert screen(text) == "crisis"


@pytest.mark.parametrize("text", ["I can't do this anymore", "I cannot cope with exams"])
def test_concern_phrases(text):
    assert screen(text) == "concern"


@pytest.mark.parametrize("text", [
    "I wanna dance at the fest",
    "I wish I was at home",
    "I do not want to write this exam",
    "I can't do this assignment",
    "ghar jana chahta hoon",
    "",
])
def test_everyday_phrases_do_not_trigger(text):
    assert screen(text) == "none"
