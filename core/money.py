"""Indian-style money formatting: 1,23,45,678.90 and amounts in words (lakh / crore)."""
from decimal import ROUND_HALF_UP, Decimal

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def format_inr(value, symbol=""):
    """Decimal('1234567.5') -> '12,34,567.50' (Indian digit grouping)."""
    if value is None or value == "":
        return ""
    amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{symbol}{whole}.{fraction}"


def _below_thousand(n):
    words = []
    if n >= 100:
        words += [_ONES[n // 100], "Hundred"]
        n %= 100
    if n >= 20:
        words.append(_TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else ""))
    elif n:
        words.append(_ONES[n])
    return words


def _integer_words(n):
    if n == 0:
        return ["Zero"]
    words = []
    for divisor, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        if n >= divisor:
            chunk = n // divisor
            words += (_integer_words(chunk) if chunk >= 1000 else _below_thousand(chunk)) + [name]
            n %= divisor
    return words + _below_thousand(n)


def amount_in_words(value):
    """Decimal('45250.50') -> 'Rupees Forty-Five Thousand Two Hundred Fifty and Fifty Paise Only'."""
    amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rupees, paise = divmod(int(amount * 100), 100)
    text = "Rupees " + " ".join(_integer_words(rupees))
    if paise:
        text += " and " + " ".join(_below_thousand(paise)) + " Paise"
    return text + " Only"
