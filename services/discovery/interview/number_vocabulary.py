"""The number words of the interview and the words beside a number that tell what it is, in English and Arabic (WEB-062), and what
is nearly one of them: "fifty thousnd" is not 50, so a misspelt word beside a number leaves the whole wording unread, and the
question is asked again. Nothing is corrected here."""
from __future__ import annotations

import re
from functools import lru_cache


def word_table(rows: dict) -> dict:
    return {w: n for n, words in rows.items() for w in words.split()}


# The words as `_tokens` compares them: "ه" for "ة", "ي" for "ى", a bare alef.
ONES = word_table({
    1: "one single واحد واحده", 2: "two اثنان اثنين اتنين ثنتين", 3: "three ثلاثه ثلاث تلاته تلات", 4: "four اربعه اربع", 5: "five خمسه خمس",
    6: "six سته ست", 7: "seven سبعه سبع", 8: "eight ثمانيه ثماني ثمان تمانيه تمن تمان", 9: "nine تسعه تسع"})
TEENS = word_table({
    10: "ten عشره عشر", 11: "eleven حداشر احداشر", 12: "twelve اتناشر اطناشر اثناشر", 13: "thirteen تلتاشر تلاتاشر تلطاشر ثلطعش ثلاثطعش",
    14: "fourteen اربعتاشر اربعطاشر اربعطعش", 15: "fifteen خمستاشر خمسطاشر خمسطعش", 16: "sixteen ستاشر سطاشر سطعش",
    17: "seventeen سبعتاشر سبعطاشر سبعطعش", 18: "eighteen تمنتاشر تمنطاشر ثمنطعش", 19: "nineteen تسعتاشر تسعطاشر تسعطعش"})
BEFORE_TEN = word_table({1: "احد احدي", 2: "اثنا اثني اثنتا اثنتي"})  # only in "احد عشر": "الاحد" is Sunday
TENS = word_table({
    20: "twenty عشرين عشرون", 30: "thirty ثلاثين ثلاثون تلاتين", 40: "forty fourty اربعين اربعون", 50: "fifty خمسين خمسون",
    60: "sixty ستين ستون", 70: "seventy سبعين سبعون", 80: "eighty ثمانين ثمانون تمانين", 90: "ninety ninty تسعين تسعون"})
HUNDREDS = {**word_table({100: "ميه مئه مائه ميت", 200: "ميتين ميتان ميتي مئتين مئتان مئتي مائتين مائتان مائتي"}),
             **{f"{one}{hundred}": n * 100 for n, ones in {3: "ثلاث ثلث تلات تلت", 4: "اربع ربع", 5: "خمس", 6: "ست", 7: "سبع", 8: "ثمان ثمن تمان تمن",
                                                           9: "تسع"}.items() for one in ones.split() for hundred in ("ميه", "مئه", "مائه", "ميت")}}
# A whole number in one word: the Arabic dual ("فرعين" is two branches).
WHOLE = word_table({2: "فرعين فرعان مخزنين مخزنان مستودعين مستودعان يومين يومان"})
HUNDRED = {"hundred", "hundreds", "hundered", "hunderd"}
SCALES = word_table({
    1000: "k thousand thousands thousend grand الف الفا الاف الوف تلاف", 10 ** 5: "lakh lakhs lac lacs", 10 ** 7: "crore crores",
    10 ** 6: "m mn mln mio million millions milion millon مليون مليونا ملايين", 10 ** 9: "bn billion billions مليار مليارا مليارات",
    10 ** 12: "trillion trillions تريليون", 12: "dozen دسته درزن"})
TWO_SCALES = word_table({1000: "الفين الفان الفي", 10 ** 6: "مليونين مليونان مليوني", 10 ** 9: "مليارين ملياران"})
ALONE = set("thousand million billion trillion lakh crore dozen الف مليون مليار تريليون دسته".split())  # "a million" and "مليون" are 1,000,000
PARTS = {**word_table({"0.5": "half نصف نص ½", "0.25": "quarter ربع ¼"}), "¾": "0.75"}
FRACTIONS = set("quarters third thirds fifth tenth ارباع ثلث ثلثي ثلثين".split())  # "three quarters of a million" is not read
POINT = {"point", "فاصل", "فاصله"}
AND, TO = {"and", "&", "و"}, {"or", "to", "till", "until", "او", "الي", "حتي", "ولا"}
# "above fifty thousand and ten branches" are two numbers: nobody has thousands of these. People and orders may be thousands.
COUNTED = set("branch branches warehouse warehouses store stores shop shops location locations day days week weeks month months year years"
              " فرع فروع فرعا مخزن مخازن مستودع مستودعات محل محلات متجر متاجر يوم ايام يوما شهر اشهر شهور شهرا اسبوع اسابيع سنه سنوات سنين".split())
MANY = set("employee employees staff people person persons worker workers customer customers supplier suppliers item items order orders"
           " موظف موظفين موظفا موظفون شخص اشخاص عامل عمال عميل عملاء مورد موردين صنف اصناف طلب طلبات".split())
# "50 thousand or 100 units": the second number counts these.
UNITS = set("unit units piece pieces pcs box boxes carton cartons pallet pallets container containers truck trucks ton tons tonne tonnes kg kilo kilos litre litres liter liters"
            " metre metres meter meters hour hours قطعه قطع وحده وحدات حبه حبات علبه علب كرتون كرتونه كراتين صندوق صناديق حاويه حاويات شاحنه شاحنات طن اطنان كيلو كجم لتر متر امتار ساعه ساعات".split())
MONTHS = ("january february march april june july august september october november december jan feb mar apr jun jul aug sept sep oct nov dec"
          " يناير فبراير مارس ابريل مايو يونيو يوليو اغسطس سبتمبر اكتوبر نوفمبر ديسمبر كانون شباط اذار نيسان ايار حزيران تموز اب ايلول تشرين"
          " محرم صفر ربيع جمادي رجب شعبان رمضان شوال ذو ذي").split()
# Ordinary words that are one letter off "fifty", "ثمانون" and the like.
ORDINARY = set("""nifty forth thirsty weighty mighty height weight unity elven eileen ائتمان تحسين تعاين تعينه تسميها تسميهم ثلاثيه عشريه
               تكون ستكون ياتي ميزان مرتين سنتين شهرين بعدين تعيين تسعير تسعيره بعينه تشرين تسميه رسميه""".split())
# A lone "thousand" is 1,000 behind these words. Behind another one it may be counted: "a few thousand", "fivty thousand", "fifty odd thousand".
BEFORE_ONE = set("""a an above over than exceed exceeds exceeding beyond below under within to from at is are be about around approx approximately nearly almost
    least most upto up reach reaches hits by with pay pays only just exactly till until if when sar aed egp qar usd eur sr qr le dh dhs riyal riyals rial rials dirham dirhams
    pound pounds dollar dollars limit limits amount amounts value total sum worth order orders sales purchases
    for the this and or not my our your give live line fine mine nice hour there these then""".split()) | ORDINARY
COUNTS = {"few", "couple", "several", "some", "many", "of", "per", "every", "each", "dozens", "كام", "كم", "بضع", "بضعه", "عده", "كل", "كذا"}
# Nobody has hundreds of these: "above five hundred 2 managers sign".
SIGNERS = set("manager managers director directors partner partners owner owners accountant accountants signature signatures approval approvals approver approvers"
              " signer signers exception exceptions time times level levels step steps مدير مدراء مديرين شريك شركاء محاسب محاسبين توقيع تواقيع توقيعات موافقه موافقات مره مرات".split())


def cuts(words, times: int = 1) -> set:
    """`words`, and each of them without any one letter (`times` letters)."""
    out = set(words)
    for _ in range(times):
        out |= {w[:i] + w[i + 1:] for w in out for i in range(len(w))}
    return out


NEAR_COUNT = cuts(w for table in (ONES, TEENS, TENS, HUNDREDS) for w in table
                  if len(w) > 3 and (w.isascii() or table in (TENS, HUNDREDS)))  # "fivty thousand", "خمسن ألف"
ORDINAL = re.compile(r"second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\w+(?:ieth|teenth|teen)")
# Words written together: "fivehundred", "onehundredandfifty".
_TOGETHER = sorted((w for w in (*ONES, *TEENS, *TENS, *HUNDRED, *SCALES, "and") if w.isascii() and len(w) > 2 and w[-1] != "s"), key=len, reverse=True)
GLUED, PIECE = re.compile(rf"(?:{'|'.join(_TOGETHER)}){{2,}}"), re.compile("|".join(_TOGETHER))
_NEAR_TENS = cuts(w for table in (TEENS, TENS, HUNDREDS) for w in table if len(w) > 4 + (table is HUNDREDS))
_NEAR_SCALES = cuts(("thousand", "million", "billion"), 2) | cuts(("hundred", "مليون", "مليار", "ملايين"))
_ODD_SCALES = {"افل", "تالاف", "الفف", "ءالاف", "الالاف"}
LIKE_SCALES = {"bullion", "pillion", "minion", "مليان"}  # ordinary words, but "2 bullion" may be two billion
_NO_SCALES = {"billing", "milling", "husband", "محليا", "ماليا", "ليكون"} | LIKE_SCALES  # ordinary words that are as near


@lru_cache(maxsize=2048)
def misspelt(word: str) -> bool:
    """`word` is nearly "thousand" or "fifty" ("thousnd", "fivty five thousand"): a letter too many, missing, wrong or in the wrong place."""
    if word in _ODD_SCALES or word.startswith(("thousand", "million", "hundred")):  # "thousandish"
        return True
    if len(word) > 12:  # no number word is as long, and a long one would take long
        return False
    near = cuts((word,))
    if word not in _NO_SCALES and not _NEAR_SCALES.isdisjoint(near):
        return True
    return word not in ORDINARY and not ORDINAL.fullmatch(word) and not _NEAR_TENS.isdisjoint(near)
