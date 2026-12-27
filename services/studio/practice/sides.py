"""Whose money a question is about. Every figure of `ask` stands on the customers' side (what we sell, what customers owe and pay us), on the suppliers' side (what we
buy, owe and pay) or on neither: `SIDE`. `signs` reads from the words of a question which sides they speak of, and `fits` lets a figure through only when they speak of
no other side than its own.

The rule: a figure of one side is shown only when the words say whose money it is, by a word that belongs to one side ("supplier", "bills", "sales", «مبيعات») or by
who pays whom. "Invoice", "order", "unpaid" and "late" say neither, also beside "our" or "the company", and so do "debt" and "payment" unless they are "our" own, so "unpaid
invoices" and "are the company invoices overdue" speak of both sides. When both sides are spoken of, or somebody who pays cannot be placed, no figure fits and the visitor
gets the buttons of both.

Whoever pays us stands on the customers' side and whoever we pay on the suppliers', whatever the words call them, so "what do we owe customers" speaks of both. "It" that pays is
the company: "company invoices it has not paid" is what we owe. The words are plain (see `ask._plain`): no signs, one spelling for Arabic letters that look alike."""
from __future__ import annotations

import re
from typing import Optional

IN, OUT = "customers", "suppliers"   # money that comes in, money that goes out
SIDE = {**dict.fromkeys(("receivables", "overdue", "owed_until", "sales_month", "sales_waiting", "sales_by_customer", "sales_by_branch", "best_customer", "best_item", "largest_order",
                         "customer_orders"), IN), **dict.fromkeys(("payables", "purchases_month"), OUT),
        # Of the whole company, or the answer says itself whose document it is. `ask.find` looks at the side of a document's money.
        **dict.fromkeys(("waiting", "who_approves", "vat_month", "record_state", "low_stock", "stock_on_hand", "bank_balance"))}


def fits(question: Optional[str], sides: set) -> bool:
    """Whether the figure stands on the side the words speak of. One of neither side always fits."""
    return SIDE.get(question) is None or sides <= {SIDE[question]}


# What a word does in a question about money. A word that no line has says nothing about who pays.
_DOES = {word: kind for kind, words in {
    "us": "we i us me ours نحن انا احنا", "firm": "company business it شركه شركتنا", "who": "who whom whose anyone anybody he she they him her them مين", "customer": "debtor debtors", "supplier": "creditor creditors داين داينون داينين داينان",
    # Verbs. Who stands before "owe" pays, who stands behind it is paid; "owed" turns round behind "is".
    "owe": "owe owes owing pay pays paying settle settles", "owed": "owed paid settled", "get": "collect collects collected receive receives received", "sell": "sell sells selling sold",
    "charge": "invoiced billed charged",   # whoever invoices is paid, like a seller; but "invoiced" alone says no side
    "buy": "buy buys buying bought purchased purchasing spend spends spending spent purchase purchases مشتريات شرا", "make": "make makes made making",
    # Nouns, and what is said of them.
    "debt": "debt debts payment payments دين ديون دفعه دفعات مدفوعات سداد تسديد", "account": "receivable receivables payables balance رصيد", "paper": "invoice invoices bill bills فاتوره فواتير",
    "order": "order orders ordered طلب طلبات طلبيه طلبيات امر اوامر", "open": "due unpaid outstanding payable مستحق مستحقه مستحقات استحقاق موعد باقي بقي مدفوع مدفوعه", "late": "late overdue delayed arrears متاخره متاخرات",
    # Between them.
    "to": "to الي", "from": "from", "by": "by", "with": "with", "of": "of", "for": "for", "upon": "عند لدي", "at": "on at in about مع عن في", "our": "our my companys",
    "is": "is are am was were be been being get gets got", "does": "do does did have has had will would should must may might can could",
    "and": "and or that which what how much many when هل كم ما متي اي الذي الذين التي اللي و"}.items() for word in words.split()}
_ABOUT = {"customer": "customer", "supplier": "supplier", "sales": "sales", "sell": "sales", "invoice": "paper", "order": "order"}   # any other word, by what `ask` says it is about
_OWN = {"customer": IN, "sales": IN, "sell": IN, "supplier": OUT, "bill": OUT, "bills": OUT, "receivable": IN, "receivables": IN, "payables": OUT}   # and which side a word is on by itself
_PARTIES, _WORDS_BEFORE = ("us", "firm", "who", "customer", "supplier"), ("to", "from", "by", "with", "of", "for", "upon", "at")
_VERBS, _OWNED = ("owe", "owed", "get", "sell", "charge", "buy", "earn"), ("debt", "buy", "paper", "order", "account", "sales", "open")   # in Arabic whose they are stands right behind them
_NOUNS = (*_OWNED, "late", "ours", "they")
_PASSED = (None, "our", "open", "late")   # between somebody and the word they belong to: "owe all our late suppliers"
# Whether somebody pays, by the word before them: "to X" is paid; "from X", "by X", «على X» pays. Beside some words it is another way round, or nothing is said (None).
_PAYS = {"to": False, "from": True, "by": True, "upon": True,
         ("to", "sell"): True, ("to", "sales"): True, ("by", "sell"): False, ("to", "charge"): True, ("by", "charge"): False, ("from", "charge"): False, ("to", "paper"): True, ("from", "paper"): None, ("to", "order"): None, ("from", "buy"): False, ("of", "buy"): True,
         ("of", "debt"): True, ("with", "debt"): False, ("for", "debt"): False, ("from", "ours"): None, ("upon", "ours"): None}
# Arabic verbs say themselves who does it: we pay, we are paid, somebody pays, buys, or is owed.
_ARABIC = tuple((kind, re.compile(rf"[وف]?(?:{shape})")) for kind, shape in (
    ("ours", r"علينا|س?ن(?:دين|دفع|سدد|شتري)\w*|(?:دفع|سدد)[^\Wلت]?نا\w*|(?:اشتري|شري|صرف|انفق)نا\w*|مشترياتنا"),
    ("theirs", r"علي(?:ه|ها|هم)|مستحقاتنا|(?:استلم|قبض|حصل)نا\w*"),
    ("they", r"[يت]دين\w*|(?:ال)?مدين(?:ه|ون|ين|ان|ا)?|س?[يت](?:دفع|سدد)\w*|(?:دفع|سدد)(?:وا|ا|ت|ها|ه|وها)?|[يت]?تاخر(?:ت|وا|ون)?|(?:ال)?متاخر(?:ون|ين|ان|ا)?"),
    ("they_buy", r"اشتر(?:ي|ت|وا|و)|[يت]شتر\w+"), ("earn", r"[يت]ستحق(?:ون|ان|وا)?")))
_IT_PAYS = re.compile(r"[وف]?س?ت(?:دفع|سدد)ها")   # «لم تدفعها» without a name behind it: the company, a customer or you has not paid them
_TELL = frozenset("tell show give gives let remind help send get list ask قل تقول وضح اعرض اظهر اذكر".split())   # "tell us", «قل لنا»
_NOT_OURS = frozenset("which each every any what another اي كل".split())   # "which company owes us"
_BESIDE = frozenset("the a all any both still now currently already also not".split())   # may stand between "is" and whom it asks about: "are all the customers owed"
_FIRST = frozenset("best top worst most biggest largest highest".split())   # "best sellers" are items


def _kinds(words: list, about: dict) -> list:
    """(what it does, the word) for every word; an Arabic "to" that is written onto its word stands before it."""
    out: list = []
    for before, word, after in zip(["", *words], words, [*words[1:], ""]):
        bare = re.sub(r"^[وف]?(?:ال|لل?)?(?=\w{3})", "", word)
        kind = next((kind for kind, shape in _ARABIC if shape.fullmatch(word)), None) if not word.isascii() else None
        concept = about.get(word)
        if word in ("من", "ومن"):   # "who" before a verb, else "from"
            kind = "who" if after in ("الذي", "الذين", "التي", "اللي", "لم", "لا", "ما", "هو", "هم") or any(shape.fullmatch(after) for _, shape in _ARABIC[1:]) else "from"
        elif re.fullmatch(r"[وف]?(?:لمن|لنا|لي|منا)", word):
            if before not in _TELL:
                out.append(("from" if word.endswith("منا") else "to", "ل"))
                kind = "who" if word.endswith("لمن") else "us"
        elif re.fullmatch(r"(?:ديون|دين|دفعات|مدفوعات|سداد)نا", bare):
            out.append(("our", "نا"))
            kind = "debt"
        elif word == "were" and after in ("late", "overdue", "owed", "owing", "paying") and (not out or out[-1][0] == "and"):   # "what were owed": "we're", typed without its sign
            out.append(("us", "we"))
        elif bare == "مدينه" and before.endswith("ذمم"):
            kind, word = "account", "receivables"
        elif bare == "بيع" and out and out[-1][0] in ("paper", "order"):   # «فواتير البيع»; «ما بيع لنا» is a verb
            kind = "sales"
        elif concept == "sell" and word.startswith("seller") and before not in _FIRST:
            kind = "supplier"
        elif word == "payable" and before in ("account", "accounts"):
            kind, word = "account", "payables"
        kind = kind or _DOES.get(word) or _DOES.get(bare) or _ABOUT.get(concept)
        if kind == "firm" and word != "it":   # not in a name ("Al Khaima company"); "which company" may be any, "which company invoices" are ours
            kind = None if "customer" in (about.get(before), about.get(after)) else "who" if before in _NOT_OURS and after not in ("amount", "amounts") and (_DOES.get(after) or _ABOUT.get(about.get(after))) not in _OWNED else kind
        last = [k for k, _ in out if k][-2:]
        if last[-1:] == ["us"] and (_DOES.get(word) or _DOES.get(bare)) in ("customer", "supplier"):   # "are we debtors", «نحن دائنون»
            kind = "owe" if kind == "customer" else "get"
        elif kind == "paper" and ((word.isascii() and "d" in word) or (before in ("we", "i", "they") and not word.endswith("s")) or (after in ("us", "me") and last and last[-1] in _PARTIES)):
            kind, word = "charge", "invoiced"   # a verb: "invoicd" by its "d", "did we bill customers", "who invoices us". "Are the company invoices" has the noun
        if re.match(r"و?ل", word) and kind in ("customer", "supplier", "firm"):
            out.append(("to", "ل"))
        if kind == "who" and out and out[-1][0] in ("customer", "supplier"):   # "customers who"
            kind = "and"
        out.append((kind, word))
    paying = any(w in ("payment", "payments") for w in words)
    for i, (kind, word) in enumerate(out):
        if kind == "make":
            out[i] = ("owe" if paying else kind, word)
        elif word == "علي":   # "on" somebody, or "on me" before «للموردين»
            behind = next((k for k, _ in out[i + 1:] if k is not None), None)
            out[i] = ("upon" if behind in _PARTIES else "ours" if behind == "to" else None, word)
    return out


class _Reading:
    """The words of one question, and which way the money goes in it: `sure` where the words say so, `likely` where they only lean that way."""

    def __init__(self, words: list, about: dict):
        said = _kinds(words, about)
        self.kinds, self.words = [kind for kind, _ in said], [word for _, word in said]
        self.sure, self.likely, self.others_buy, self.either = set(), set(), False, False

    def before(self, i: int) -> int:
        """Where the word stands that somebody at `i` belongs to, -1 for none."""
        return next((j for j in range(i - 1, -1, -1) if self.kinds[j] not in _PASSED), -1)

    def behind_a_word(self, i: int) -> bool:
        """Whether somebody at `i` stands behind "to", "from" or the like."""
        return self.before(i) >= 0 and self.kinds[self.before(i)] in _WORDS_BEFORE

    def pays(self, i: int, yes: Optional[bool], kind: Optional[str] = None, sure: bool = True) -> None:
        """Somebody at `i` pays, or is paid, or neither (None). Money comes in when we are paid or somebody else pays. "It" is the company where it pays;
        "it is paid" may be said of the invoice as well."""
        if self.words[i] == "it" and not (yes and (kind in ("owe", "owed") or self.kinds[self.before(i)] == "by")):
            self.sure |= {IN, OUT} if kind == "owed" else set()
        elif yes is not None:
            side = OUT if (self.kinds[i] in ("us", "firm")) == yes else IN
            (self.sure if sure else self.likely).add(side)
            self.others_buy |= side == IN and kind in ("buy", "they_buy")

    def by_the_words_before(self, i: int) -> bool:
        """What the words before somebody say: "owed to us", "by customers", "owe suppliers", «ديون العملاء». False when they say nothing."""
        kinds, word, at = self.kinds, self.words[i], self.before(i)
        by, beside = kinds[at] if at >= 0 else None, next((kind for kind in reversed(kinds[:i]) if kind), None)
        if not word.isascii() and beside in _OWNED:   # «ديون العملاء», «فواتير الموردين»
            self.pays(i, True if beside == "debt" or (beside == "buy" and kinds[i] == "customer") else None, beside)
        elif by in _WORDS_BEFORE and not (by == "for" and kinds[i + 1:i + 2] == ["to"]):   # "for us to pay" is what we pay
            left, right = [j for j in range(at) if kinds[j] in _VERBS + _NOUNS], (j for j in range(i + 1, len(kinds)) if kinds[j] in _VERBS + _NOUNS)
            to = left[-1] if left else next((j for j in right if kinds[j] not in ("sales", "paper", "order", "buy")), None)
            if by == "from" and left and kinds[to] in ("open", "late"):   # "invoices unpaid from suppliers": the invoices are from them
                to = next((j for j in reversed(left) if kinds[j] in ("paper", "buy")), to)
            of = kinds[to] if to is not None else None
            if of == "paper" and next((kind for kind in reversed(kinds[:at]) if kind != "and"), None) in ("to", "from"):   # "invoices to and from the company"
                self.either = True
                return True
            if kinds[i] == "us" and of == "paper" and (by in ("by", "for", "with", "at") or (by == "from" and to != left[-1])):   # "unpaid invoices by us", "invoices unpaid from us": ours, or not paid by us?
                self.either = True
                return True
            each = by == "by" and at == i - 1 and of != "owed" and kinds[i] == "supplier" and not word.endswith("s")   # "by supplier"
            theirs = of == "paper" and self.words[at] == "ل"   # «الفواتير للموردين» are the suppliers' invoices
            ours = kinds[i] in ("us", "firm") and (by, of) == ("from", "paper") and to == left[-1]   # "invoices from us"
            self.pays(i, False if ours else None if each or theirs else _PAYS.get((by, of), _PAYS.get(by)), of)
        elif by in ("ours", "earn") or (by in ("owe", "owed", "sell", "charge") and self.words[at].isascii()):   # "owe us", "sold us", "invoiced us", «ندفع الموردين»
            self.pays(i, by in ("sell", "charge"))
        else:
            return False
        return True

    def by_the_noun_behind(self, i: int) -> bool:
        """ "Customer invoices" say no more than "customer"; customers pay "customer debts" and "customer purchases". "Supplier debts" are ours, "suppliers debts" are theirs."""
        behind = self.kinds[i + 1] if i + 1 < len(self.kinds) else None
        debts = self.kinds[i] not in ("us", "firm") and (behind == "debt" or self.words[i + 1:i + 2] in (["purchase"], ["purchases"]))
        if debts and self.words[i].isascii():
            self.pays(i, True if self.kinds[i] != "supplier" or self.words[i].endswith("s") else None, behind)
        return self.words[i].isascii() and (debts or behind in ("paper", "order", "account", "sales"))

    def by_the_verb(self, i: int) -> None:
        """What somebody does or has done to them: "customers owe", "are we owed", "who do we owe", «يدفع الموردون»."""
        kinds, us, by = self.kinds, self.kinds[i] in ("us", "firm"), self.kinds[self.before(i)] if self.before(i) >= 0 else None
        theirs = next((kind for kind in ("they", "they_buy") if kind in kinds), None)
        if theirs:
            return self.pays(i, True, theirs)
        if self.words[i] in ("us", "me", "ours"):   # behind a word that no line has nobody knows what is done to us, unless somebody tells us something
            self.sure |= set() if i and self.words[i - 1] in _TELL else {IN, OUT}
            return None
        # "Is" turns the verb round only when it asks about them: "are we invoiced", not "what is the amount we invoiced".
        asked = by == "is" and all(kinds[k] == "our" or self.words[k] in _BESIDE for k in range(self.before(i) + 1, i))
        others = False   # stand before the verb: "customers we owe", "who do we owe"
        for j in range(i + 1, len(kinds)):
            verb, between = kinds[j], kinds[i + 1:j]
            if verb in _PARTIES:
                others |= verb != kinds[i] and not self.behind_a_word(j)
            elif verb in _VERBS or (verb in ("open", "late") and (asked or "is" in between)):
                break
        else:
            return self.without_a_verb(i, us, by, others)
        if (us or kinds[i] == "who") and not others and {"paper", "order", "debt"} & set(between):   # "do we have invoices not paid": by whom?
            return None
        a_noun = kinds[j + 1:j + 2] in (["paper"], ["order"], ["debt"])   # "are the company overdue invoices", "customers' unpaid invoices": said of the noun
        said, turned = self.words[j], "is" in between or (asked and "does" not in between)   # "are we owed", not "are customers that have paid"
        if others:
            if not us and not (kinds[i:i + 2] == ["who", "is"] and "and" in between):   # "who are the customers that owe us"
                self.pays(i, verb in ("sell", "charge", "get"), verb)
        elif said == "owed" and not turned and not us and next((kind for kind in kinds[j + 1:] if kind not in _PASSED), None) not in _PARTIES:
            self.sure |= {IN, OUT}   # "suppliers owed": they owed, or they are owed
        elif said in ("paid", "settled") and kinds[i] == "firm" and "does" not in kinds[:j] and "is" not in kinds[:j] and next((kind for kind in kinds[j + 1:] if kind), None) == "paper":
            self.sure |= {IN, OUT}   # "the company not paid invoices": those it has not paid, or its own?
        elif verb == "late" or kinds[j + 1:j + 3] == ["to", "owe"]:   # "are we late", "customers are due to pay"
            self.pays(i, None if a_noun else True, "owe" if {"owe", "with", "at"} & set(kinds[j + 1:j + 3]) else None)
        elif verb == "open":   # "what are customers due"
            self.pays(i, None if said == "outstanding" or a_noun or (us and ({"paper", "order"} & set(kinds) or any(kind is None and word not in _BESIDE for kind, word in zip(between, self.words[i + 1:j])))) else False)
        else:
            self.pays(i, (verb in ("owe", "owed", "buy")) != (turned and said in ("owed", "paid", "settled", "sold", "bought", "invoiced", "billed", "charged")), verb)
        return None

    def without_a_verb(self, i: int, us: bool, by: Optional[str], others: bool) -> None:
        kinds = self.kinds
        if by == "is" and kinds[self.before(i) - 1:self.before(i)] == ["late"]:   # "how late are we"
            self.pays(i, True)
        elif us and {"payment", "payments"} & set(self.words[i + 1:]) and "to" not in kinds[i:]:   # "do we have unpaid payments": from whom?
            self.likely |= {IN, OUT}
        elif "debt" in kinds:   # "do we have debts", "payments we made"; "who are we in debt to" asks for whoever is paid
            self.pays(i, us or not others or not {"to", "with"} & set(kinds[i:]), sure=not us)
        elif not us and "open" in kinds and "does" in (by, *kinds[i + 1:i + 2]):   # "what do customers have outstanding"
            self.pays(i, True)
        elif us and ("open" in kinds and "paper" not in kinds or "make" in kinds and "order" in kinds):   # "what do we have outstanding", "orders we made": either way
            self.likely |= {IN, OUT}

    def whole(self, document: bool) -> None:
        """What a word says without anybody beside it."""
        somebody = [i for i, kind in enumerate(self.kinds) if kind in _PARTIES and (not self.behind_a_word(i) or self.words[self.before(i)] == "for")]
        for i, kind in enumerate(self.kinds):
            if kind in ("ours", "theirs", "they_buy"):
                self.sure.add(OUT if kind == "ours" else IN)
                self.others_buy |= kind == "they_buy"
            elif kind == "our" and next((k for k in self.kinds[i + 1:] if k not in _PASSED), None) == "debt":   # "our late payments", not "our customers' payments"
                self.likely.add(OUT)
            elif kind == "owe" and self.kinds[i - 1:i] == ["to"] and not document and not any(j < i for j in somebody):   # "what is left to pay": by us
                self.sure.add(OUT)
            elif kind == "paper" and self.words[i].isascii() and not self.words[i].endswith("s") and self.kinds[max(self.before(i), 0)] == "firm" and self.kinds[max(self.before(self.before(i)), 0)] == "does":
                self.sure |= {IN, OUT}   # "who did the company invoice": whom it invoiced, or its invoice?
            elif self.words[i] == "got" and "paper" in self.kinds and not {"have", "has"} & set(self.words[:i]) and next((k for k in self.kinds[i + 1:] if k), None) not in _VERBS:
                self.either = True   # "unpaid invoices we got": sent to us?
            elif kind is None and re.match(r"[وف]?(?:دفع|سدد)", self.words[i]):   # a form of "pay" that no line has, as «دفعلنا»
                self.either = True
            elif _IT_PAYS.fullmatch(self.words[i]) and self.kinds[i + 1:i + 2] not in ([party] for party in _PARTIES):
                self.either = True


def signs(words: list, about: dict, document: bool = False) -> set:
    """The sides that the words speak of. `about` says what `ask` takes each word for. Beside a `document` its number says what it is, not the word "bill" or "it"."""
    read = _Reading([word for word in words if word != "it" or not document], about)   # beside a document "it" is the document
    read.whole(document)
    for i, kind in enumerate(read.kinds):
        if kind in _PARTIES and not read.by_the_words_before(i) and not read.by_the_noun_behind(i):
            read.by_the_verb(i)
    found = {_OWN[kind] for kind in read.kinds if kind in _OWN} | {_OWN[word] for word in read.words if word in _OWN and not document} | (read.sure or read.likely)
    if "buy" in read.kinds and not read.others_buy:
        found.add(OUT)
    if read.either and OUT not in found:
        return {IN, OUT}
    if found or document:   # a document's number says itself whose it is
        return found
    if any(kind in ("paper", "order", "debt", "open", "late", "owe", "owed") or (kind == "they" and "مدين" not in word) for kind, word in zip(read.kinds, read.words)):   # "company invoices", "is anything unpaid", "late payments": whose?
        return {IN, OUT}
    return found


def issued(words: list, about: dict) -> bool:
    """Whether the words say that somebody invoiced somebody."""
    return any(kind == "charge" for kind, _ in _kinds(words, about))
