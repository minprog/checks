from checkpy import *
from _default_checks import checkStyle, checkMypy

import inspect

exclude("*")
require(file.name)

SUITS = ["Hearts", "Diamonds", "Clubs", "Spades"]
VALUES = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS_SET = set(SUITS)
VALUES_SET = set(VALUES)


def getClass(name: str) -> type:
    """Get a class from the student's module."""
    module = getModule()

    if not hasattr(module, name):
        raise AssertionError(f"expected class `{name}` to be defined in {file.name}")

    cls = getattr(module, name)

    # checkpy wraps everything callable in a Function object, unwrap it
    cls = getattr(cls, "_function", cls)

    if not isinstance(cls, type):
        raise AssertionError(f"expected `{name}` to be a class")

    return cls


def assertAttributes(obj: object, *attributes: str) -> None:
    """Assert that each attribute is present on obj."""
    for attribute in attributes:
        if not hasattr(obj, attribute):
            raise AssertionError(
                f"expected class `{type(obj).__name__}`"
                f" to have an attribute `{attribute}`"
            )


def assertMethod(cls: type, method: str) -> None:
    """Assert that the method is defined in cls."""
    if not hasattr(cls, method) or not callable(getattr(cls, method)):
        raise AssertionError(
            f"expected method `{method}()` to be defined in class `{cls.__name__}`"
        )


def assertParameters(cls: type, method: str, *parameters: str) -> None:
    """Assert that the method accepts exactly the given parameters."""
    args = inspect.getfullargspec(getattr(cls, method)).args

    if len(args) != len(parameters):
        raise AssertionError(
            f"method `{method}()` in class `{cls.__name__}` accepts"
            f" {len(args)} parameter(s), expected {len(parameters)}"
        )

    for parameter in parameters:
        if parameter not in args:
            raise AssertionError(
                f"expected method `{method}()` in class `{cls.__name__}`"
                f" to accept a parameter `{parameter}`"
            )


def assertDeckValid(deck: object) -> None:
    """Assert that the deck holds 52 distinct, valid cards."""
    card_class = getClass("Card")
    seen = set()

    cards = getattr(deck, "_cards")

    if len(cards) != 52:
        raise AssertionError(f"found {len(cards)} cards in the deck, expected 52")

    for card in cards:
        if not isinstance(card, card_class):
            raise AssertionError(
                f"the cards in the deck are not instances of class `Card`,"
                f" instead found `{type(card).__name__}`"
            )

        assertAttributes(card, "suit", "value")

        if card.suit + card.value in seen:
            raise AssertionError(
                f"found the {card.value} of {card.suit} in the deck at least twice"
            )
        seen.add(card.suit + card.value)

        if card.value not in VALUES_SET or card.suit not in SUITS_SET:
            raise AssertionError(
                f"found an invalid card in the deck: {card.value} of {card.suit}"
            )


@passed(checkStyle, checkMypy, hide=False)
def testCardClass():
    """class `Card` bestaat"""
    getClass("Card")


@passed(testCardClass, hide=False)
def testCardInitializer():
    """class `Card` wordt correct geinitialiseerd"""
    Card = getClass("Card")
    assertMethod(Card, "__init__")
    assertParameters(Card, "__init__", "self", "suit", "value")

    for suit in SUITS:
        for value in VALUES:
            card = Card(suit=suit, value=value)
            assertAttributes(card, "suit", "value")

            if card.suit != suit:
                raise AssertionError(
                    f"class `Card` was initialized with suit {card.suit!r},"
                    f" expected {suit!r}"
                )

            if card.value != value:
                raise AssertionError(
                    f"class `Card` was initialized with value {card.value!r},"
                    f" expected {value!r}"
                )


@passed(testCardInitializer, hide=False)
def testCardDescription():
    """methode `description()` in class `Card` geeft de juiste output"""
    Card = getClass("Card")
    assertMethod(Card, "description")

    for suit in SUITS:
        for value in VALUES:
            card = Card(suit=suit, value=value)
            description = card.description().strip()

            if description != f"{value} of {suit}":
                raise AssertionError(
                    f"`description()` returned {description!r} for a card with"
                    f" suit {suit!r} and value {value!r},"
                    f" expected {f'{value} of {suit}'!r}"
                )


@passed(testCardDescription, hide=False)
def testDeckInitializer():
    """class `Deck` bestaat en wordt correct geinitialiseerd"""
    Deck = getClass("Deck")
    assertMethod(Deck, "__init__")
    assertParameters(Deck, "__init__", "self")

    deck = Deck()
    assertAttributes(deck, "_suits", "_values")

    if not all(suit in SUITS_SET for suit in deck._suits):
        raise AssertionError(
            "expected `deck._suits` to contain all possible suits"
            " after initialization"
        )

    if not all(value in VALUES_SET for value in deck._values):
        raise AssertionError(
            "expected `deck._values` to contain all possible values"
            " after initialization"
        )


@passed(testDeckInitializer, hide=False)
def testInstantiateCards():
    """de kaarten worden aangemaakt in de deck"""
    deck = getClass("Deck")()
    assertAttributes(deck, "_cards")
    assertDeckValid(deck)


@passed(testInstantiateCards, hide=False)
def testShuffle():
    """de deck verandert en blijft compleet na `shuffle()`"""
    Deck = getClass("Deck")
    deck = Deck()

    assertMethod(Deck, "shuffle")
    assertParameters(Deck, "shuffle", "self")

    original = [card.value + card.suit for card in deck._cards]
    deck.shuffle()
    shuffled = [card.value + card.suit for card in deck._cards]

    if original == shuffled:
        raise AssertionError("the deck did not change on shuffle()")

    assertDeckValid(deck)


@passed(testShuffle, hide=False)
def testDeal():
    """`deal()` geeft de bovenste kaart terug en haalt die uit de deck"""
    Deck = getClass("Deck")
    deck = Deck()

    assertMethod(Deck, "deal")
    assertParameters(Deck, "deal", "self")

    deck.shuffle()

    for _ in range(52):
        nCards = len(deck._cards)
        topCard = deck._cards[-1]

        card = deck.deal()

        if len(deck._cards) != nCards - 1:
            raise AssertionError(
                f"deal() changed the amount of cards from {nCards}"
                f" to {len(deck._cards)}, expected {nCards - 1}"
            )

        if card is not topCard:
            raise AssertionError(
                f"deal() returned the {card.value} of {card.suit},"
                f" but the top card was the {topCard.value} of {topCard.suit}"
            )

        if deck._cards and deck._cards[-1] is topCard:
            raise AssertionError(
                "deal() removed a card other than the top card from the deck"
            )
