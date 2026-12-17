from enum import StrEnum

MAX_SHEETS = 100


class PrintFormat(StrEnum):
    STANDARD = "standard"
    DOMINO = "domino"

    @property
    def attempts(self) -> tuple[int | None, ...]:
        if self == PrintFormat.DOMINO:
            return (1, 2)
        return (None,)


class BonusCode(StrEnum):
    ADD_2 = "add_2"
    ADD_3 = "add_3"
    ADD_4 = "add_4"
    MULTIPLY_2 = "multiply_2"
    MULTIPLY_3 = "multiply_3"
    MULTIPLY_4 = "multiply_4"

    @property
    def label(self) -> str:
        operator, _, value = self.value.partition("_")
        symbol = "+" if operator == "add" else "×"
        return symbol + value
