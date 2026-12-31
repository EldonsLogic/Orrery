"""The free-form side of the demo interview (WEB-062): the owner talks, and the host lists what it understood with the
owner's own words. Nothing on that list counts until the owner says yes. A plain answer to the question on the screen
(`_direct`) is read by code and counts at once; the owner sees it again on the plan page and the approval page. Without an AI
connection this module is not used."""
from __future__ import annotations

import json
import re

from agui.events import ENGINE_MARKERS
from interview.agent import SENTINELS, VAT_NUMBER
from interview.extract import (MAX_OWNER_TEXT, _norm, answers_too, asks, clean_untrusted, is_unknown,
                               parse_deterministic, plain_choice, plain_yes_no, question_mark)
from interview.catalog import instantiate_module
from interview.free_text import REGISTRATION, hide_registration, hold, named_number, nudge, number_alone, read_by_code, tell, unfit_number, vat_number_in, without_marks
from interview.limits import LIMITS, left_over, limits_in, said
from interview.number_words import number_values, read
from interview.session import MAX_QUOTE
from quote.pricebook import MARKET_CURRENCY

from . import _paths as P
from . import currency
from .server import ENGINE_NAME

_MARK = "\ufdd0"  # not a character: no text has it
MOST_SHOWN = 5  # numbers that one question names
SHORT = 8  # words: longer text is a description, never one answer (a paragraph is not a company name)
# What an owner writes in place of a registration number, as `_plain_words` has it: there is none, or the company is not
# registered (any more). "were not registered" is "we're" without its mark; "we were not" is about another time.
_NO_NUMBER = re.compile(r"(?:no )?(?:none|nothing|no (?:vat )?number|not (?:yet|applicable)|n a"
                        r"|(?:we|i) (?:have (?:none|no (?:vat )?number)"
                        r"|(?:dont|do not) have (?:one|it|any|(?:a|the|my|our) (?:vat )?number))|(?:its )?not (?:here|with (?:me|us)|at hand|to hand))"
                        r"(?: yet| right now| now| at hand| to hand| with me| with us| here)*"
                        r"|(?:لا )?(?:(?:لا يوجد|ما في|مفيش|بدون)(?: (?:لدي|لدينا|عندي|عندنا))?"
                        r"|(?:ليس|مش|مو|ما|لا)(?: الرقم)? (?:لدي|لدينا|عندي|عندنا|معي|معنا|معايا|معانا))(?: رقم(?: ضريبي)?)?(?: (?:بعد|الان|حاليا|دلوقتي))?")
_UNREGISTERED = re.compile(r"(?:no )?(?:were |(?:(?:we|i|it|the company|our company) )?(?:(?:are|am|is|have|has) )?)"
                           r"(?:(?:not|no longer|arent|isnt) (?:vat )?registered|de ?registered)(?: (?:for|from) vat)?(?: yet| any ?more)?"
                           r"|(?:لا )?(?:(?:(?:نحن|احنا|شركتنا|الشركه) )?"
                           r"(?:غير|مش|مو|لسنا|ليست|لم نعد|ما عدنا|لم تعد(?: الشركه| شركتنا)?) (?:مسجلين|مسجلون|مسجله)"
                           r"|الغينا (?:التسجيل|تسجيلنا))(?: (?:في|من) (?:الضريبه|ضريبه القيمه المضافه))?(?: بعد)?")

_ABOUT_VAT = re.compile(r"\bv ?a ?t\b|\btrn\b|\btax(?:es|ed|able)?\b|\bzatca\b|regist|ضريب|لقيمه المضافه|[منت]سجي?ل|سجلنا")


def _short(text: str) -> bool:
    return 0 < len(_norm(text).split()) <= SHORT


def about_vat(text: str) -> bool:
    """A statement that names VAT, tax, ZATCA or a registration."""
    return not asks(text) and bool(_ABOUT_VAT.search(_plain_words(text)))


def _plain_words(text: str) -> str:
    return _norm(text).replace("\u0629", "\u0647")  # the two are typed interchangeably at the end of a word


# The short name of each line, the same words the plan screen uses ("Company name"), so the two cannot drift.
NAMES = {lang: json.loads((P.REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))["planOrigins"]["line"]
         for lang in ("en", "ar")}


# The owner keeps what the list has, below our question which amount holds. The question names these words (`limit_keep`).
_KEEP = re.compile(r"(?:(?:ok|okay|yes|no|please|نعم|لا|طيب) )*(?:(?:keep|leave) (?:it|them|that|the list|the (?:old|listed|same) (?:one|number|amount|limit)s?)(?: (?:as (?:it|they) (?:is|are|was|were)|as is|the same|unchanged))?"
                   r"|(?:keep|leave) as is|as (?:it|they) (?:is|are)|(?:(?:خل|خلي|اترك|سيب|ابق|ابقي)(?:ها|ه|هم)? )?(?:كما|زي ما|مثل ما) (?:هي|هو|هم))(?: (?:please|thanks|من فضلك|لو سمحت|شكرا))?")

MONEY = ("q_sales_order_threshold", "q_po_threshold")
PERCENT = ("q_discount_threshold",)


def _currency(s, waiting: bool = False) -> str:
    """The currency the owner named, else the one of the country they named, else none. By code, never by the AI. With `waiting`, a change
    that still waits for their yes counts too: a new amount came with it, an old one did not."""
    said = {k: v for q in ("q_country", "q_currency")
            for k, v in {**(s.answers.get(q) or {}).get("values", {}), **((s.pending.get(q) if waiting else None) or {})}.items()
            if v not in SENTINELS}  # a usual setting's marker is no currency
    return str(said.get("currency") or MARKET_CURRENCY.get(str(said.get("country", "")).upper(), ""))


def _unsendable(value) -> bool:
    """The engine's name (ADR-0016) or a character that cannot be sent."""
    text = json.dumps(value, ensure_ascii=False)
    return bool(ENGINE_NAME.search(text)) or any("\ud800" <= c <= "\udfff" for c in text)


def sendable(text: str) -> str:
    """`text` with "…" for each word that cannot be sent (`_unsendable`). The facts beside such a word stay."""
    return re.sub(rf"(?<![^\W_])[^\W_]*?(?:{ENGINE_NAME.pattern})[^\W_]*|[\ud800-\udfff]+", "…", text, flags=re.I)


def _own(text: str) -> str:
    """Marks the owner's own words in a reply: the chat stream refuses words that name our inner parts, and those of the owner
    may look like one ("Cairo SQL")."""
    return _MARK + text.replace(_MARK, "") + _MARK


def split_own(text: str) -> tuple:
    """(the reply without the marks, [start, end] of each place with the owner's own words), as `agui.events` takes them."""
    out, own = "", []
    for i, part in enumerate(text.split(_MARK)):
        own += [(len(out), len(out) + len(part))] if i % 2 else []
        out += part
    return out, own


def _not_typed(values: dict, text: str) -> bool:
    """A value of the AI holds a word that the stream refuses, and the owner did not type it so ("site_config" for "site config")."""
    return any(m[0].lower() not in text.lower() for m in ENGINE_MARKERS.finditer(json.dumps(values, ensure_ascii=False)))


def _direct(q, text: str) -> bool:
    """A plain answer to the question on the screen, which code reads without the AI: yes or no, one number, the name of
    one option, or "I don't know". Anything that says more, or that reads like an instruction to us, goes to the AI."""
    if clean_untrusted(text, MAX_OWNER_TEXT)[1]:
        return False
    if asks(text):
        return False  # also "skip?": a question takes no usual setting
    n = len(_norm(text).split())
    if is_unknown(text):
        return n <= 5 and not answers_too(text)  # "60 days later" and "yes, not sure when" say more; "skip this one" does not
    if q.type == "boolean":
        return plain_yes_no(text) is not None
    if q.type == "choice":
        return plain_choice(q, text)
    if q.type in ("integer", "number") and n > 1:
        return False  # "2 branches" is not an answer about days
    return n <= 4 and parse_deterministic(q, text) is not None


_NUMBER_NAMED = re.compile(r"\b(?:vat|tax|trn)(?: registration)? (?:number|no|id)\b|\btrn\b|(?:الرقم|رقم(?:ي|نا)?(?: التسجيل)?) (?:ال)?ضريبي|رقم الضريبه")


_VAT_BESIDE = re.compile(r"\b(?:vat|tax|trn)\b", re.I)  # "VAT: 3000…"


def names_vat_number(text: str) -> bool:
    """A short message about the VAT number itself, also as a question ("why do you need my VAT number?")."""
    said = _plain_words(text)
    return len(said.split()) <= SHORT and bool(_NUMBER_NAMED.search(said))


# What people say about the number alone: why it is needed, that they have it or will send it. A word that is missing here costs one reading
# by the AI; one too many would drop what the owner said, so no word of the business stands here.
_ABOUT_NUMBER = frozenset(_plain_words(
    "a about again an and are at can cant could did do does dont enter find for get give got hand has have havent hello here hi how i id ill im "
    "in is it its ive later me mean my need no not now of ok okay on our please put say send should soon still tell thank thanks that the this "
    "to today tomorrow type u us wait want we well what whats when where which why will with write yes yet you your "
    "لماذا ليش ليه ما ماذا هو هي هل كيف متى أين وين إلى على عن من في مع هذا هذه تحتاج تحتاجون تحتاجه تحتاجونه تريد تريدون أحتاج نحتاج لازم "
    "معي معنا معايا عندي عندنا لدي لدينا ليس لا لم لن مش مو بعد الآن حاليا دلوقتي لاحقا بعدين غدا بكرة اليوم قريبا سوف أكتب أكتبه نكتب "
    "أرسل أرسله سأرسل سأرسله سنرسل سنرسله أعطيك سأعطيك أضع أدخل لك لكم نعم حسنا طيب شكرا فضلك يعني معنى "
    "number identity card go رقم الرقم رقمي رقمنا رقمه هوية الهوية هويتي تفضل تفضلوا").split())


def more_than_number(text: str) -> bool:
    """The message says something besides the VAT number, its name and what people say about it alone. One number behind the name of
    a registration number, "C.R.: 123456789", says nothing more."""
    if named_number(text):
        return False
    if typed := vat_number_in(text, True)[0]:
        text = _VAT_BESIDE.sub(" ", text.replace(typed, " "))
    rest = _NUMBER_NAMED.sub(" ", _plain_words(without_marks(hide_registration(text, VAT_NUMBER))))
    return not number_alone(text) and any(w not in _ABOUT_NUMBER for w in rest.split())


def no_number(q, text: str) -> bool:
    """The answer to a question for a registration number is that there is none, or none at hand."""
    return q.id in REGISTRATION and (plain_yes_no(text) is False or not_registered(text)
                                     or q.id == VAT_NUMBER and is_unknown(text) and _direct(q, text)
                                     or not asks(text) and bool(_NO_NUMBER.fullmatch(_plain_words(text))))


def not_registered(text: str) -> bool:
    """The whole message says that the company is not registered (for VAT)."""
    return not asks(text) and bool(_UNREGISTERED.fullmatch(_plain_words(text)))


def propose_not_registered(iv, s, text: str) -> None:
    """Answer the question about VAT registration with No, in the owner's words."""
    said = " ".join(clean_untrusted(text, MAX_OWNER_TEXT)[0].split())[:MAX_QUOTE]
    iv.propose(s, iv.catalog.get("q_vat_registered"), {"vat_registered": False}, said)


def again(q) -> str:
    """The line that asks `q` once more. A required question has no usual setting to offer."""
    return "needed" if q.required else "retry"


def _show(q, values: dict, lang: str) -> str:
    labels = {v: names.get(lang) or names["en"] for v, names in q.options}
    out = []
    for v in values.values():
        for x in v if isinstance(v, list) else [v]:
            shown = labels.get(x) if not isinstance(x, (int, float)) or isinstance(x, bool) else f"{int(x) if x == int(x) else x:,}"
            if (shown or str(x)) not in out:
                out.append(shown or str(x))
    return " / ".join(out)


def _value(q, values: dict, lang: str, currency: str) -> str:
    """`_show` for a reply: a name or another text is in the owner's own words, an amount has its currency and a share its %."""
    text = _show(q, values, lang)
    if q.type in ("text", "text_pair"):
        return _own(text)
    return f"{currency}\u00a0{text}" if currency and q.id in MONEY else f"{text}%" if q.id in PERCENT else text


def _sentence(said: dict) -> str:
    """The owner's whole sentence around the quoted words."""
    before, after = said.get("around", ("", ""))
    return _own(sendable(before + said.get("quote", "") + after))


# Words that can turn the rest of a sentence around ("we are not registered"). A sentence with one of them is never shortened.
# "were" is no such word here: `_norm` makes it of "we're".
_TURNS = frozenset(_norm("no not never none neither nor nobody nothing nowhere cannot cant dont doesnt didnt wont wouldnt couldnt shouldnt mustnt neednt aint wasnt "
                         "werent arent isnt havent hasnt hadnt without only but except unless until instead rather used was stopped "
                         "لا ليس ليست ليسوا لسنا لست لم لن ما مش مو مب غير بدون دون بلا عدا لكن فقط الا حتي كنا كان كانت سوي").split())


def _turned(text: str) -> bool:
    """In Arabic "and" and "so" are one letter in front of the word."""
    return any(w in _TURNS or (w[0] in "وف" and w[1:] in _TURNS) for w in _norm(text).split())


def about_chat(text: str) -> bool:
    """For a message in which nothing was found: it is a question, a greeting or a bare yes without a figure, so mostly about the chat
    itself ("how does this work?", "thank you", "okay")."""
    from .sector import greeting  # it needs this module first
    return (asks(text) or greeting(text) or plain_yes_no(text) is True) and not any(map(str.isdigit, text))


class _Quotes:
    """The owner's words beside the lines of one list. A sentence stands there in full once, where it comes up first. After that a
    line quotes only the words that count for it, as the plan page marks them."""
    def __init__(self):
        self._shown = set()

    def of(self, said: dict) -> str:
        whole = _sentence(said)
        if whole in self._shown and said.get("quote") and not _turned(" ".join(said.get("around", ()))):
            return _own(sendable(said["quote"]))
        self._shown.add(whole)
        return whole


class Talk:
    def __init__(self, interviewer, port):
        self.iv, self.port = interviewer, port
        self.unheard = False  # there was no AI to read the latest message

    @staticmethod
    def open(s) -> list:
        """Question ids waiting for the owner's yes."""
        return [q for q, a in s.answers.items() if a["status"] == "proposed"] + list(s.pending)

    def listed(self, s) -> dict:
        """What the list that waits for a yes has now."""
        return {q: s.pending.get(q) or s.answers[q]["values"] for q in self.open(s)}

    def doubted(self, s) -> list:
        """The limits on the list for which the owner wrote another amount, which is not in it."""
        return [q for q in s.doubts if q in self.open(s)]

    def _settle(self, s, yes: bool) -> str:
        """Take the owner's yes or no to the list; the key of what we say. A yes to a list with an amount that the owner has questioned keeps nothing:
        it does not say which amount holds, so we ask again (`summary`)."""
        if yes and self.doubted(s):
            return ""
        for qid in [q for q in self.iv.catalog.ids() if q in s.pending]:  # the country before the VAT answers that came with it
            self.iv.resolve_contradiction(s, qid, yes)
        for qid in [q for q, a in s.answers.items() if a["status"] == "proposed"]:
            (self.iv.confirm if yes else self.iv.reject)(s, qid)
        self.iv.advance(s)
        return "saved" if yes else "removed"

    def on_list(self, s, text: str, words: dict):
        """The reply to the list that waits for a yes: yes, no, or "keep it" at the question which amount holds. None for anything else."""
        if (answer := plain_yes_no(text)) is not None:
            return [words[k] for k in (self._settle(s, answer),) if k]
        if self.doubted(s) and _KEEP.fullmatch(_plain_words(text)):
            self.iv.begin_turn(s)
            s.doubts.clear()  # the list comes back with its number, and that one waits for a yes
            return []
        return None

    def on_list_by_code(self, s, text: str, words: dict) -> list:
        """The same without an AI, where code reads the limits and nothing else beside a list or below the question about an amount."""
        lines = self.on_list(s, text, words)
        if lines is None and vat_number_in(text)[0]:
            self.pass_over(s, text)
        elif lines is None and (s.offers or any(q in LIMITS for q in self.open(s))):
            tell(self.iv, s, text, None, limits_too=True)
        return lines or []

    def pass_over(self, s, text: str) -> None:
        """A message that nobody reads beside a list: an amount in it still holds the yes."""
        hold(s, clean_untrusted(text, MAX_OWNER_TEXT)[0])

    def can_finish(self, s) -> bool:
        """Every required question is answered, so the rest may take the usual settings."""
        return s.state != "complete" and all(q.id in s.answers for q in self.iv.catalog.questions if q.required)

    def reply(self, s, text: str, words: dict, lang: str) -> list:
        """Handle one owner message; the lines to say before the summary or the next question."""
        waiting, self.unheard = self.open(s) or bool(s.offers), False
        if self.open(s) and (lines := self.on_list(s, text, words)) is not None:
            return lines
        if not waiting and _norm(text) == _norm(words["usual_reply"]):
            if self.can_finish(s):
                self.iv.use_defaults(s)
            return []  # a required answer is missing: its question is asked again
        q = self.iv.catalog.get(s.current) if s.current else None
        if not waiting and q and no_number(q, text):
            return self.without_number(s, q, text, words)
        if not waiting and q and q.id in REGISTRATION and unfit_number(q, text, self.iv.country(s), named=q.id == VAT_NUMBER and names_vat_number(text)):
            asked = s.retries.get(q.id, 0) <= self.iv.max_retries  # not in a finished plan; a needed VAT number says itself how to go on
            digits = instantiate_module().number_digits(q.keys[0], self.iv.country(s))
            other = sum(c.isdigit() for c in text) == digits  # as long as ours: a phone number behind its name, or two numbers
            unfit = [words["number_bare" if other else "number_unfit"].format(digits=digits),
                     *([words["number_go_on"].format(reply=words["no_number_reply"])] if asked and not (q.id == VAT_NUMBER and self.iv.number_needed(s)) else [])]
            if not more_than_number(text):
                self.iv.begin_turn(s)  # it goes nowhere: neither to the AI nor into a list that waits for a yes
                return unfit
            lines = self._read(s, None, text, words, lang, hidden=False)  # the number is hidden from the AI, and no answer
            taken = q.id in self.open(s) or words["number_misfit"].split("{")[0] in " ".join(lines)  # it was for another country, which the message names
            return lines if taken else unfit + lines
        if not waiting and q and _direct(q, text):
            return self._answer(s, text, words)
        return self._read(s, q, text, words, lang)

    def _read(self, s, q, text: str, words: dict, lang: str, hidden: bool = True) -> list:
        """What the AI reads in the message, and code in the numbers. `q`: the question that it may answer when the AI is down. `hidden`: say that
        a number was left out."""
        waiting = self.open(s) or bool(s.offers)
        only = q is not None and q.id == VAT_NUMBER and not waiting and bool(vat_number_in(text, True)[0]) and not more_than_number(text)
        before = self._country(s)
        r = tell(self.iv, s, text, self.port, rest=not only, limits_too=True)
        dropped = r.dropped
        for qid in [x for x in r.understood if _unsendable({**s.answers[x], "around": None}) or _not_typed(s.answers[x]["values"], text)]:
            self.iv.reject(s, qid)
            r.understood.remove(qid)
            r.dropped += 1
        for qid in [x for x in r.changed if _unsendable(s.pending[x]) or _not_typed(s.pending[x], text)]:
            self.iv.resolve_contradiction(s, qid, False)
            r.changed.remove(qid)
            r.dropped += 1
        if r.dropped > dropped:
            self.pass_over(s, text)  # an amount in what was taken off again is nowhere
        kept = [words["kept"].format(question=q.text[lang], value=_value(q, s.answers[q.id]["values"], lang, _currency(s)))
                for q in map(self.iv.catalog.get, r.kept)]
        self.unheard = r.failed
        moved = self._moved(before, s, r.moved, words, lang) if r.moved else []
        if r.misfit:  # for the country before, beside the name of the new one
            q_country, digits = self.iv.catalog.get("q_country"), instantiate_module().number_digits("vat_number", self._country(s))
            moved.append(words["number_misfit"].format(country=_show(q_country, {"country": self._country(s)}, lang), digits=digits))
        if r.failed:
            by_code = (r.limits or r.unplaced or r.asked) and _short(text)  # by code: not a longer message that nobody reads
            lines = [*([] if by_code else [words["ai_down"]]), *([words["flagged"]] if r.suspicious else []), *moved, *kept]
            # a number that code read is waiting for a yes: then the message is not also an answer
            if q and not waiting and not self.open(s) and not s.offers and not r.suspicious and _short(text):  # and it is not called a longer one
                about_else = q.id in LIMITS and number_values(text)  # "our building is 4500"
                lines = kept + ([words["retry"]] if about_else else self.by_code(s, text, words))
            return lines + ([words["say_no"]] if self.open(s) and not self.doubted(s) else [])
        lines = [words[k] for k, on in (("flagged", r.suspicious), ("outside", r.other_requests),
                                        ("hidden_number" if self.iv.takes_number(s) else "number_not_asked", r.hidden and hidden), ("left_out", r.dropped)) if on] + moved + kept
        if lines or r.understood or r.changed or r.asked or r.unplaced:
            return lines
        if q and not waiting and q.id in REGISTRATION and not about_chat(text):  # "our accountant keeps it": there is no usual setting to take
            s.retries[q.id] = s.retries.get(q.id, 0) + 1
            self.iv.advance(s)
        # beside a list with a limit, the sentence below the list says what stays (`_unchanged`)
        return [] if any(x in LIMITS for x in self.open(s)) else [words["nothing" if not q or waiting or s.current == q.id else "skipped"]]

    @staticmethod
    def _country(s):
        """The country that the owner named last, also while it waits for a yes."""
        return (s.pending.get("q_country") or (s.answers.get("q_country") or {}).get("values") or {}).get("country")

    def _moved(self, before, s, qids: list, words: dict, lang: str) -> list:
        """What became of the registration numbers that were for the country `before`, now that the owner named another one."""
        q, country, rules = self.iv.catalog.get("q_country"), self._country(s), instantiate_module()
        lines = [words["number_moved"].format(country=_show(q, {"country": before}, lang), numbers=self._joined([NAMES[lang][x] for x in qids], words))]
        if VAT_NUMBER in qids and rules.vat_applies(country) and (digits := rules.number_digits("vat_number", country)):
            lines.append(words["number_moved_ask"].format(country=_show(q, {"country": country}, lang), digits=digits))
        return [" ".join(lines)]

    def _limits(self, s, qids, words: dict, lang: str, waiting: bool = False) -> dict:
        """The names of these limits and the values that they have now, for a question about them."""
        rows = [(self.iv.catalog.get(q), s.pending.get(q) if waiting and q in s.pending else (s.answers.get(q) or {}).get("values")) for q in qids]
        return {"limits": self._joined([words[f"limit_{q}"] for q in qids], words),
                "old": self._joined([_value(q, values, lang, _currency(s, waiting=waiting)) for q, values in rows if values], words)}

    @staticmethod
    def _joined(items: list, words: dict) -> str:
        out = "".join(items[:1])
        for x in items[1:]:
            out = words["limit_and"].format(first=out, next=x)
        return out

    def _wrote(self, typed: list, words: dict) -> str:
        return self._joined([_own(sendable(x)) for x in dict.fromkeys(map(said, typed))][:MOST_SHOWN], words)

    @staticmethod
    def _offered(s) -> list:
        """The limits that the question on the screen is about: the first one that waits for it, and others with the same amount and no value yet."""
        first = next(iter(s.offers))
        values = s.offers[first]["values"]
        same = [q for q, o in s.offers.items() if o["values"] == values and q not in s.answers and (q in PERCENT) == (first in PERCENT)]
        return same if len(values) == 1 and first in same else [first]

    def ask_limit(self, s, words: dict, lang: str) -> str:
        """The one question about an amount that code did not take for a limit by itself (`limits.limits_in`)."""
        qids = self._offered(s)
        offer, about = s.offers[qids[0]], self._limits(s, qids, words, lang)
        if len(offer["values"]) == 1:
            value = _value(self.iv.catalog.get(qids[0]), {qids[0]: offer["values"][0]}, lang, _currency(s))
            return words["limit_change" if about["old"] else "limit_set"].format(value=value, **about)
        kind = "percent" if qids[0] in PERCENT else "amount"
        return " ".join([words["limit_pick"].format(amounts=self._wrote(offer["typed"], words), **about), words[f"limit_just_{kind}"],
                         *([words["limit_stays"].format(**about)] if about["old"] else [])])

    def later(self, s, words: dict) -> list:
        """Beside a list that waits for a yes: the amounts that we ask about after it."""
        return [words["limit_next"].format(amounts=self._wrote([x for o in s.offers.values() for x in o["typed"]], words))] if s.offers else []

    def on_offer(self, s, text: str, words: dict):
        """The reply to the question about an amount (`ask_limit`): yes, no, "I don't know", "usual settings" or another amount. None for anything
        else: it is read like any message, and the question comes back."""
        qids = self._offered(s)
        offer, answer = s.offers[qids[0]], plain_yes_no(text)
        if answer is None and not asks(text):  # "no thanks", «لا شكرا»: here it can only be a no
            answer = plain_yes_no(" ".join(w for w in _norm(text).split() if w not in ("thanks", "thank", "you", "شكرا")))
        if _norm(text) == _norm(words["usual_reply"]):  # the limits that have no value yet are asked for first (`Interviewer.use_defaults`)
            s.offers.clear()
            if self.can_finish(s):
                self.iv.use_defaults(s)
            return []
        if answer is True and len(offer["values"]) == 1:
            self.iv.begin_turn(s)
            whole = offer["quote"].join(offer.get("around", ("", "")))
            stated = any(p.value == offer["values"][0] for p in read(whole)[1])  # a sum of ours is not in the owner's words
            quote = (offer["quote"], tuple(offer.get("around", ()))) if stated else ("",)
            for qid in qids:
                self.iv.propose(s, self.iv.catalog.get(qid), {qid: offer["values"][0]}, *quote)
                if qid in s.pending:
                    self.iv.resolve_contradiction(s, qid, True)
                elif s.answers[qid]["status"] == "proposed":
                    self.iv.confirm(s, qid)
            self.iv.advance(s)
            return [words["saved"]]
        if answer is False or is_unknown(text) and not answers_too(text) and not asks(text):
            self.iv.begin_turn(s)
            for qid in qids:
                del s.offers[qid]
            return [words["limit_left"]]
        if answer:
            return []  # a yes does not say which of two amounts it is
        if qids[0] in limits_in(clean_untrusted(text, MAX_OWNER_TEXT)[0], {}, asked=qids[0])[0]:
            tell(self.iv, s, text, None, limits_too=True)
            if qids[0] in self.open(s):  # else it was refused, and stays in the question
                s.offers.pop(qids[0], None)
            return []
        return None

    def limit_by_code(self, s, q, text: str, words: dict):
        """Without an AI: a number in the answer to the question about a limit, when the answer is not plainly that number. It is asked about, or
        the question comes back. None for any other answer: that is read as always."""
        if q is None or q.id not in LIMITS or _direct(q, text) or is_unknown(text) or asks(text) or not number_values(text) \
                or q.id in limits_in(clean_untrusted(text, MAX_OWNER_TEXT)[0], {}, asked=q.id)[0]:
            return None
        tell(self.iv, s, text, None, limits_too=True)
        return [] if self.open(s) or s.offers else [words["retry"]]

    def by_code(self, s, text: str, words: dict) -> list:
        """What code alone reads in a short message as the answer to the question on the screen. It waits for the owner's yes."""
        q = self.iv.catalog.get(s.current)
        # a company name may open like a question ("May I Foods"): there only a question mark makes it one
        question = question_mark(text) if q.id == "q_company_name" else asks(text)
        return [words[again(q)]] if is_unknown(text) or question else self._answer(s, text, words, sure=False)

    def without_number(self, s, q, text: str, words: dict) -> list:
        """The owner has no such number. Its question is left open, with a flag for a person. "Not registered" also answers
        the question about VAT registration, and waits for a yes when that is new."""
        self.iv.begin_turn(s)
        s.flag("uncertain", q.id, "the owner gave no number")
        s.retries[q.id] = self.iv.max_retries + 1
        if q.id == "q_vat_number" and not_registered(text):
            propose_not_registered(self.iv, s, text)
        self.iv.advance(s)
        return [words["no_number"]]

    def _answer(self, s, text: str, words: dict, sure: bool = True) -> list:
        """Take the message as the answer to the question on the screen; without `sure` it waits for the owner's yes."""
        asked = s.current
        took = asked in self.iv.answer(s, text, sure=sure).accepted
        if took and _unsendable(s.answers[asked]):  # not kept: a later change of it would show the old value
            del s.answers[asked]
            s.retries.pop(asked, None)
            self.iv.advance(s)
            return [words["left_out" if not sure else again(self.iv.catalog.get(asked)) if s.current == asked else "skipped"]]
        if took or (s.current != asked and is_unknown(text)):
            return []
        return [words[again(self.iv.catalog.get(asked)) if s.current == asked else "skipped"]]

    def summary(self, s, lang: str, words: dict, had: dict) -> list:
        """What is waiting for a yes, in the order of the questions, each with the owner's words (`_Quotes`). A choice or a yes/no
        that code could not read in the quoted words asks the owner to check it; a changed one always does. `had`: the list before this message."""
        lines, currency, before, quotes = [], _currency(s, waiting=True), _currency(s), _Quotes()
        for q in self.iv.catalog.questions:
            a, new = s.answers.get(q.id), s.pending.get(q.id)
            if new is not None:
                line = words["change" if read_by_code(q, new, "") else "change_unread"]
                lines.append(line.format(label=NAMES[lang][q.id], old=_value(q, a["values"], lang, before),
                                         new=_value(q, new, lang, currency), quote=quotes.of(s.said.get(q.id, {}))))
            elif a and a["status"] == "proposed":
                line = words["fact" if read_by_code(q, a["values"], a.get("quote", "")) else "fact_unread"]
                lines.append(line.format(label=NAMES[lang][q.id], value=_value(q, a["values"], lang, currency), quote=quotes.of(a)))
        return ["\n".join([words["understood"], *lines]), self._which(s, words, lang) if self.doubted(s) else self._unchanged(s, had, words, lang)] if lines else []

    def _unchanged(self, s, had: dict, words: dict, lang: str) -> str:
        """The question below the list. It first names each limit that the message left as it was, with its number, whatever the message said: the owner
        may have asked for a change in words that nobody understood, and a yes has to be about a number that they have just read."""
        now = self.listed(s)
        limits = [q for q in LIMITS if q in now]
        same = {q: now[q] for q in limits if had.get(q) == now[q]}
        if not same:
            return words["check"]
        return " ".join([*([words["limit_same"]] if now == had else []), self._above(s, same, words, lang, "limit_still"),
                         words["limit_new"] if len(limits) == 1 else words["limit_new_one"].format(example=self._example(s, next(iter(same)), words, lang)), words["check"]])

    def _example(self, s, qid: str, words: dict, lang: str) -> str:
        """How to write this limit, with the number that the list has: who copies it changes nothing."""
        return words[f"limit_example_{qid}"].format(value=_value(self.iv.catalog.get(qid), self.listed(s)[qid], lang, _currency(s, waiting=True)))

    def as_before(self, s, text: str, had: dict, words: dict, lang: str) -> list:
        """Without a list: an amount, or "raise it", that changed no answer (`had`) gets the confirmed limits with their numbers, so nobody takes it for a new limit."""
        limits = {q: s.answers[q]["values"] for q in LIMITS if s.answers.get(q, {}).get("status") == "confirmed"}
        if had != s.answers or not limits or not (left_over(clean_untrusted(text, MAX_OWNER_TEXT)[0], set(), {q: v[q] for q, v in limits.items()}) or nudge(text)):
            return []
        return [self._above(s, limits, words, lang, "limit_as_before")]

    def _above(self, s, limits: dict, words: dict, lang: str, line: str) -> str:
        """`line` with these limits and their numbers: "sales orders above AED 75,000"."""
        return words[line].format(limits=self._joined([words["limit_above"].format(limit=words[f"limit_{q}"], value=_value(self.iv.catalog.get(q), v, lang, _currency(s, waiting=True)))
                                                       for q, v in limits.items()], words))

    def _which(self, s, words: dict, lang: str) -> str:
        """The question below a list with an amount that the owner has questioned: which one holds, and how to keep the one, take the other or drop the list."""
        qids = self.doubted(s)
        about, amounts = self._limits(s, qids, words, lang, waiting=True), [x for q in qids for x in s.doubts[q] if any(map(str.isdigit, x)) or number_values(x)]
        return " ".join([*([words["limit_wrote"].format(amounts=self._wrote(amounts, words))] if amounts else []), words["limit_in_list"].format(**about),
                         words["limit_keep"].format(old=about["old"], reply=words["limit_keep_reply"]),
                         *(words["limit_take" if len(qids) == 1 else "limit_write"].format(example=self._example(s, q, words, lang)) for q in qids), words["say_no"]])

    @staticmethod
    def noted(s) -> list:
        """Requests for a person, in the owner's words, once each."""
        return list(dict.fromkeys(_own(f["detail"]) for f in s.flags
                                  if f["kind"] == "outside_request" and not _unsendable(f["detail"])))
