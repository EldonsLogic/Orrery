"""What the owner writes beside a list that waits for a yes, to correct a limit in it (WEB-062). Written before the sixth change of the reader; the
right answers follow two rules and not the code:
(a) a correction that names one listed limit and one amount changes that line at once, and the new number waits for a yes;
(b) once the owner has written another amount for a listed limit and the chat has asked which number holds, a yes stores nothing until they pick one.

Each row: the sentence, then what the chat does with it in four states. ONE: sales orders 75,000 waits for a yes. TWO: purchase orders 20,000 waits
too. GIVEN: both are confirmed. NONE: no limit yet.
  shows(...)  the list has the new amount; a yes stores it
  asks(...)   the list keeps the old amount and the chat asks which one holds; a yes stores nothing
  offers(...) one question about each limit in turn, with this amount; a yes stores it. Beside a list it comes after the list. No amount (): it asks for one
  None        the sentence changes nothing; a yes is about the list as it stood"""
from typing import NamedTuple

SALES, ORDERS, DISCOUNT = "q_sales_order_threshold", "q_po_threshold", "q_discount_threshold"
ONE, TWO, GIVEN, NONE = STATES = ("one", "two", "given", "none")


class Does(NamedTuple):
    shows: dict = {}
    asks: tuple = ()
    offers: dict = {}


def shows(**x):
    return Does(shows=_ids(x))


def asks(*names, **later):
    return Does(asks=tuple(_IDS[n] for n in names), offers=_ids(later))


def offers(**x):
    return Does(offers=_ids(x))


_IDS = {"sales": SALES, "orders": ORDERS, "discount": DISCOUNT}


def _ids(x):
    return {_IDS[k]: v if isinstance(v, tuple) else (v,) for k, v in x.items()}


S90, S90_ASKED = shows(sales=90000), offers(sales=90000)
NAMES_SALES = (S90, S90, S90_ASKED, S90_ASKED)  # it corrects a line of the list; without a list it is one question
P30, P30_ASKED = shows(orders=30000), offers(orders=30000)
NAMES_ORDERS = (P30_ASKED, P30, P30_ASKED, P30_ASKED)  # beside a list that has only the sales orders: a limit that is not on the list
UNCLEAR_SALES = (asks("sales"), asks("sales"), S90_ASKED, S90_ASKED)
D15 = offers(discount=15)
NO_NAME = (shows(sales=50000), asks("sales", "orders"), offers(sales=50000, orders=50000), None)  # two limits on the list: which one?
FIVE_MORE = (asks("sales"), asks("sales", "orders"), offers(sales=80000, orders=25000), None)  # the sum only for a limit that is confirmed
BOTH = (asks("sales", orders=30000), asks("sales", "orders"), offers(sales=90000, orders=30000), offers(sales=90000, orders=30000))
SOLD = (asks("sales"), asks("sales"), offers(sales=500000), offers(sales=500000))
NOTHING = (None,) * 4

ROWS = [
    # it names the limit
    ("no, make it 90,000 for sales orders", *NAMES_SALES),
    ("no, 90,000 for sales orders", *NAMES_SALES),
    ("I meant 90,000 for sales orders", *NAMES_SALES),
    ("make it 90,000 for sales orders", *NAMES_SALES),
    ("sorry, AED 90,000 for the sales orders please", *NAMES_SALES),
    ("actually 90,000 on sales orders", *NAMES_SALES),
    ("yes but 90,000 for sales orders", *NAMES_SALES),
    ("no, sales orders should be 90,000", *NAMES_SALES),
    ("no, make sales orders 90,000", *NAMES_SALES),
    ("no, 30,000 for purchase orders", *NAMES_ORDERS),
    ("I meant 30,000 for purchases", *NAMES_ORDERS),
    ("make purchase orders 30,000 instead", *NAMES_ORDERS),
    ("no, 15% for discounts", D15, D15, D15, D15),
    ("no, sales orders above 90,000 need my approval", S90, S90, S90, S90),
    ("change the sales limit to 90,000", S90, S90, S90, S90),
    ("the limit for purchase orders should be 30,000", P30, P30, P30, P30),
    ("لا، خليها 90 ألف لأوامر البيع", *NAMES_SALES),
    ("لا، 90 ألف لأوامر البيع", *NAMES_SALES),
    ("لا، 90000 للمبيعات", *NAMES_SALES),
    ("خليها 90 ألف لأوامر البيع", *NAMES_SALES),
    ("قصدي 90 ألف لطلبات البيع", *NAMES_SALES),
    ("لأ خليها 90 ألف للبيع", *NAMES_SALES),
    ("لا، خلي المبيعات 90 ألف", *NAMES_SALES),
    ("عفوا، 30 ألف لأوامر الشراء", *NAMES_ORDERS),
    ("لا، 30 ألف لأوامر الشرا", *NAMES_ORDERS),
    ("لا، خليها 30 ألف للشرا", *NAMES_ORDERS),
    ("لا، 15% للخصومات", D15, D15, D15, D15),
    ("لا، حد الشراء 30 ألف", P30, P30, P30, P30),
    # it names none
    ("make it 50,000", *NO_NAME),
    ("no, make it 50,000", *NO_NAME),
    ("50,000", NO_NAME[0], NO_NAME[1], None, None),
    ("خليها 50 ألف", *NO_NAME),
    ("لا، 50 ألف", *NO_NAME),
    # a change by an amount
    ("5,000 more", *FIVE_MORE),
    ("raise it by 5,000", *FIVE_MORE),
    ("زودها 5000", *FIVE_MORE),
    ("أعلى بـ 5000", *FIVE_MORE),
    ("زود أوامر البيع 5000", asks("sales"), asks("sales"), offers(sales=80000), offers(sales=())),
    # two new numbers
    ("no, make it 90,000 for sales orders and 30,000 for purchase orders", *BOTH),
    ("no, 90,000 or 95,000 for sales orders", asks("sales"), asks("sales"), offers(sales=(90000, 95000)), offers(sales=(90000, 95000))),
    ("لا، خليها 90 ألف للبيع و30 ألف للشراء", *BOTH),
    ("لا، 90 ألف أو 95 ألف لأوامر البيع", asks("sales"), asks("sales"), offers(sales=(90000, 95000)), offers(sales=(90000, 95000))),
    # not plainly the new number
    ("no, don't make it 90,000 for sales orders", *UNCLEAR_SALES),
    ("I'd rather have 90,000 for sales orders", *UNCLEAR_SALES),
    ("90,000 for sales orders", *UNCLEAR_SALES),
    ("عايز 90 ألف لأوامر البيع", *UNCLEAR_SALES),
    ("لا، مش 90 ألف لأوامر البيع", *UNCLEAR_SALES),
    ("no, about 2500 for orders", asks("sales"), asks("sales"), offers(sales=2500), offers(sales=2500)),
    # a sales figure: a question at most
    ("no, our sales are 500,000", *SOLD),
    ("لا، مبيعاتنا 500,000", *SOLD),
    # a count, or another rule
    ("no, 1500 orders", *NOTHING),
    ("no, we have 2000 sales orders", *NOTHING),
    ("no, 3 branches", *NOTHING),
    ("no, make it 5,000 for expenses", *NOTHING),
    ("لا، 1500 طلب", *NOTHING),
    ("لا، عندنا 3 فروع", *NOTHING),
    ("لا، 5000 للمصاريف", *NOTHING),
]
