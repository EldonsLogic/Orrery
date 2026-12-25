"""The words of a question that ask for nothing: "good morning", "please", "can you tell me", «لو سمحت», «ممكن أعرف». `ask.find` reads the text without them.

They are taken off the start and the end of what stands between two signs, and never where they may be somebody's name: "Right owes us" and
«رصيد رجاء» stay as typed. All patterns are for plain words (see `ask._plain`): no signs, one spelling for Arabic letters that look alike."""
import re

_SOFT = r"(?:(?:please|pls|plz|kindly|also|just|quickly|really) )*"
_KNOW = r"(?:know|see|find out|check|ask(?: you)?|understand|hear|learn|get|view|have|look at)"
_ENGLISH_REQUEST = (
    rf"(?:(?:can|could|would|will) you )?{_SOFT}(?:tell|show|give|remind) (?:me|us)", rf"(?:can|could|would|will) you {_SOFT}(?:check|confirm|explain|find out|say|look up|see|list|show|tell|give)",
    rf"(?:(?:can|could|would|will) you )?{_SOFT}help (?:me|us)(?: (?:to )?{_KNOW}| with)?", r"(?:(?:please|pls|plz|kindly) )+(?:check|find out|look up)", r"would you mind (?:telling|showing|giving|checking)(?: (?:me|us))?",
    rf"(?:can|could|may|might) (?:i|we) {_SOFT}{_KNOW}", rf"(?:i|we) (?:(?:just|also|really|only) )?(?:want|wanted|need|wish|would (?:just |also |really )?(?:like|love)) to {_KNOW}",
    rf"(?:id|wed) (?:(?:just|also|really) )?(?:like|love) to {_KNOW}", rf"i wanna {_KNOW}|need to know", rf"(?:im|i am) (?:just )?(?:trying|curious|looking) to {_KNOW}",
    r"(?:(?:i|we) (?:was|am|were|are)|im) (?:just )?wondering|i wonder|just wondering", r"do you (?:happen to )?know|any idea|any chance you know",
    rf"(?:is it|would it be) possible to {_KNOW}", rf"let (?:me|us) {_KNOW}", r"(?:please )?be so kind (?:and|as to|to)(?: (?:tell|show|give) (?:me|us))?",
    r"(?:i|we) have (?:a|one|another) (?:(?:quick|small|short) )?question(?: about| for you)?|(?:(?:a|one|another|just a) )?(?:quick|small|short|simple) question(?: about)?|my question is")
_ARABIC_KNOW = (r"(?:اعرف|نعرف|اشوف|نشوف|اري|نري|اسال|استفسر|افهم|اطلع علي|تقول لي|تقولي|تقول لنا|تقلي|تخبرني|تخبرنا|توريني|تريني|تعرض لي|تعرض|تعطيني|تعطينا|تظهر لي|تتاكد|تشوف لي|تشوف|توضح لي)(?: عن)?")
_ARABIC_REQUEST = (
    rf"(?:(?:هل )?(?:من ال)?ممكن|(?:هل )?(?:يمكن|يمكنك|يمكنني|بامكانك|بامكاني|تستطيع|تقدر)|اريد|نريد|كنت اريد|اود|نود|احب|نحب|حابب|حاب|حابه|ابي|نبي|ابغي|ابغا|نبغي|عايز|عايزه|عاوز|عاوزه|بدي|بدنا|ودي|احتاج|محتاج)(?: (?:لو سمحت|من فضلك))?(?: ان)? {_ARABIC_KNOW}",
    r"قل لي|قل لنا|قولي|قلي|اخبرني|اخبرنا|خبرني|وريني|ارني|اعرض لي|اعطني|اعطيني|عطني|عطيني|هات(?: لي)?|اظهر لي|وضح لي|ذكرني",
    r"(?:لدي|عندي) (?:سوال|استفسار)(?: (?:بسيط|سريع|صغير))?(?: عن)?|سوال(?: (?:بسيط|سريع|صغير))?|سوالي(?: هو)?")
REQUEST = re.compile(rf"(?:{'|'.join((*_ENGLISH_REQUEST, *_ARABIC_REQUEST))})(?: (?:if|whether|اذا كان|اذا كانت|ما اذا كان|اذا))?(?= |$)")

_PLEASE = (r"لو سمحت(?:م|ي)?|اذا سمحت(?:م|ي)?|لو (?:تكرمت|تفضلت)(?:م|ي)?|اذا تكرمت(?:م|ي)?|من فضلك(?:م)?|لطفا|فضلا|تكرما|بعد اذنك|عن اذنك|(?:الله )?يعطيك العافيه|الله (?:يخليك|يسعدك)|بالله عليك|"
           r"يا (?:سيش|سيشنا|اخي|صديقي|استاذ|فندم)")
# No name by itself: gone before a question, and alone between two signs.
GREETING = re.compile(
    r"(?:(?:hi|hello|hey|hiya|howdy|greetings|good (?:morning|afternoon|evening|day))(?: (?:there|team|all|everyone|again|seshna|sesh|sir|madam))*|dear (?:team|all|seshna|sesh|sir|madam|assistant)|seshna|sesh|"
    r"how are you(?: (?:today|doing))*|(?:please|pls|plz|kindly)|(?:many thanks|thanks|thank you|thx)(?: (?:a lot|so much|very much|again|and))*|sorry(?: to (?:bother|ask|disturb)(?: you)?(?: again)?)?|excuse me|pardon(?: me)?|"
    r"(?:و?عليكم السلام|(?:ال)?سلام عليكم)(?: ورحمه الله)?(?: وبركاته)?|(?:صباح|مسا) (?:الخير|النور)|تحيه طيبه|مرحبا(?: (?:بك|بكم))?|اهلا(?: (?:وسهلا|بك|بكم|سيش|سيشنا))*|اهلين|هاي|الو|كيف (?:الحال|حالك|حالكم)|"
    rf"عفوا|معذره|اسف|اسفه|شكرا(?: (?:لك|لكم|جزيلا))*|{_PLEASE})(?= |$)")
# These may be a name ("Right", «طيب», «سلام»), so a question has to follow.
STARTER = re.compile(r"(?:ok|okay|alright|all right|so|well|now|then|um|hmm|oh|great|perfect|cool|nice|sure|yes|right|actually|exactly|roughly|approximately|about|by the way|btw|question|طيب|تمام|هلا|سلام|(?:ال)?رجا|حسنا|اوكي|اوك|اذن|ممتاز)(?= |$)")
# How a question starts. In Arabic not one about "him" or "her": «سلام كم عليه» asks what Salam owes.
QUESTION = re.compile(
    r"(?:(?:whats?|which|whos?|whom|whens?|where|why|hows?|tell|show|give|list|check|let|explain|display|view|find|help|please|pls|plz|kindly|can|could|would|may (?:i|we)|quick|"
    r"do (?:we|you|i|our|any|customers|clients|suppliers|the)|does (?:any|our|the)|did (?:we|our|any|customers)|have (?:we|you|our|any)|has (?:any|our|the)|(?:is|are) (?!(?:late|overdue|our|the|an?|due|owing|still|not)\b)\w+ \w+|"
    r"i (?:want|need|would|have|was|am|just|wonder|wanted)|im|id|we (?:want|need|would|have|owe)|any|our|the)\b(?!.*\b(?:he|she|it|his|her|its)\b)|"
    r"(?!(?:و?كم|هل) (?:\w+ )?(?:عليه|عليها|دفع|دفعت|اشتري|اشترت|طلب|طلبت|يدين|تدين)\b)و?(?:كم|ما|ماذا|من|مين|هل|متي|اي|وش|ايش|شو|كيف|اين|وين|عندنا|لدينا|لنا|علينا|هناك|يوجد|توجد|اعرض|ممكن|اريد|اود)\b"
    r"(?!.*(?:مبيعات|مشتريات|فواتير)(?:ه|ها)\b))")
END = re.compile(
    r"(?:^|(?<= ))(?:(?:and )?(?:many thanks|thanks|thank you|thx)(?: (?:a lot|so much|very much|again|in advance|sir|madam))*|please|pls|plz|if you (?:please|can|could|dont mind|know)|if (?:possible|i may(?: ask)?|(?:that|it)(?: is)? (?:ok|okay|possible))|"
    r"by any chance|by the way|btw|when you (?:can|have (?:a|one) (?:moment|minute|second))|(?:do|would) you know|(?:can|could|would) you (?:please )?(?:tell|show) (?:me|us)|i wonder|exactly|actually|really|roughly|approximately|again|then|anyway|sir|madam|maam|seshna|sesh|"
    rf"و?شكرا(?: (?:لك|لكم|جزيلا|مقدما))*|و?مشكور(?:ين)?|{_PLEASE}|(?:اذا|لو|ان) (?:ممكن|امكن)|لو تسمح|ما عليك امر|جزاك الله خيرا|بالضبط|تقريبا|فعلا|مره (?:اخري|ثانيه)|(?<=نا )رجا)$")
# Behind one of these the last words are a name: "how much do we owe to Please".
BEFORE_A_NAME = frozenset("from to by for of with at on the a an من الي علي عند لدي مع عن".split())
ADVERBS = frozenset("actually really exactly roughly basically please".split())   # "do we actually owe": out of the middle, behind one of these
BEFORE_AN_ADVERB = frozenset("do does did have has is are we i you customers clients suppliers who what which how much many".split())
# Beside one of these alone a word may still be a name: "please Best Buy: receivables".
SMALL = frozenset("please pls plz hi hello hey thanks thank you ok okay so well right now any there is are do have got we tell show give me us exactly actually really لو سمحت من فضلك شكرا مرحبا بالضبط تقريبا فعلا الحين هلق دلوقتي".split())
SOFT_SIGN = re.compile(r"\s*[,.!?;،؛؟\n]")
