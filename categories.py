"""Xarajat nomidan kategoriyani aniqlash: "non" -> Oziq-ovqat, "benzin" -> Transport.

Kategoriya bazaga yozilmaydi, har safar nomdan hisoblanadi: ro'yxat to'ldirilsa,
eski yozuvlar ham avtomatik to'g'ri guruhga tushadi.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    name: str
    emoji: str

    @property
    def title(self) -> str:
        return f"{self.emoji} {self.name}"


OTHER = Category("Boshqa", "📦")

# (kategoriya, kalit so'zlar). So'zlar lotin yozuvida; kirill yozuvidagi nomlar avval lotinga o'giriladi.
# Ikki so'zli kalitlar ("yo'l kira") nom ichidan qidiriladi.
_RULES: list[tuple[Category, tuple[str, ...]]] = [
    (Category("Oziq-ovqat", "🛒"), (
        "non", "go'sht", "gosht", "sut", "qatiq", "suzma", "tvorog", "smetana", "qaymoq", "pishloq",
        "sir", "tuxum", "guruch", "un", "yog'", "yog", "shakar", "tuz", "choy", "kofe", "makaron",
        "kartoshka", "piyoz", "sabzi", "sabzavot", "pomidor", "bodring", "karam", "ko'kat", "meva",
        "olma", "anor", "banan", "uzum", "qovun", "tarvuz", "limon", "mandarin", "xurmo", "yong'oq",
        "tovuq", "baliq", "kolbasa", "sosiska", "qand", "shirinlik", "konfet", "pechenye", "tort",
        "asal", "murabbo", "bozor", "oziq", "ovqatlik", "produkt", "magazin", "do'kon", "dokon",
        "supermarket", "korzinka", "makro", "havas", "suv", "sharbat", "kola", "lepyoshka",
        "xleb", "moloko", "myaso", "yaytso", "ris", "muka", "maslo", "sahar", "ovoshi", "frukti",
    )),
    (Category("Kafe va tushlik", "🍽"), (
        "obed", "tushlik", "nonushta", "kechki ovqat", "kafe", "restoran", "choyxona", "oshxona",
        "shashlik", "somsa", "lavash", "burger", "pitsa", "pizza", "fastfud", "lag'mon", "manti",
        "chuchvara", "shaurma", "hot-dog", "xot-dog", "dostavka", "yetkazib", "uzum tezkor",
        "stolovaya", "zavtrak", "uzhin",
    )),
    (Category("Transport", "⛽"), (
        "benzin", "metan", "propan", "gaz quyish", "zapravka", "taksi", "yandex", "mytaxi",
        "avtobus", "metro", "marshrutka", "damas", "yo'l kira", "yo'lkira", "poyezd", "poezd",
        "samolyot", "avia", "bilet", "parkovka", "stoyanka", "moyka", "moy almashtirish",
        "shina", "balon", "avtomobil", "mashina", "remont mashina", "ehtiyot qism", "zapchast",
        "shtraf", "jarima", "texosmotr", "sug'urta", "strahovka", "transport",
    )),
    (Category("Kommunal, ijara, aloqa", "💡"), (
        "svet", "elektr", "tok", "gaz", "suv puli", "issiq suv", "otopleniye", "isitish",
        "kommunal", "kvartplata", "chiqindi", "musor", "internet", "telefon", "paynet", "balans",
        "mobil", "uzmobile", "beeline", "ucell", "mobiuz", "humans", "televizor", "tv", "uy puli",
        "ijara", "arenda",
    )),
    (Category("Sog'liq", "💊"), (
        "dori", "apteka", "dorixona", "vrach", "shifokor", "doktor", "klinika", "poliklinika",
        "kasalxona", "bolnitsa", "analiz", "tahlil", "uzi", "stomatolog", "tish", "massaj",
        "ukol", "vitamin", "ko'zoynak", "lechenie", "davolanish",
    )),
    (Category("Kiyim", "👕"), (
        "kiyim", "oyoq kiyim", "poyabzal", "tufli", "krossovka", "etik", "ko'ylak", "shim",
        "kurtka", "palto", "kostyum", "futbolka", "paypoq", "noski", "shapka", "do'ppi", "ro'mol",
        "sumka", "odejda", "obuv",
    )),
    (Category("Uy-ro'zg'or", "🏠"), (
        "sovun", "shampun", "poroshok", "kir yuvish", "tish pastasi", "gigiyena", "salfetka",
        "qog'oz", "idish", "kastryul", "lampochka", "remont", "ta'mir", "qurilish", "bo'yoq",
        "mebel", "gilam", "parda", "texnika", "xo'jalik", "xozmag", "uy-ro'zg'or", "ro'zg'or",
        "tozalash", "chistka",
    )),
    (Category("Ta'lim va bolalar", "📚"), (
        "maktab", "kitob", "daftar", "ruchka", "kontrakt", "o'qish", "kurs", "repetitor",
        "bog'cha", "detsad", "o'yinchoq", "bola", "bolalar", "nevara", "pampers", "taglik",
        "kanstovar",
    )),
    (Category("To'y va sovg'alar", "🎁"), (
        "to'y", "toy", "sovg'a", "sovga", "hadya", "gul", "tug'ilgan kun", "ehson", "sadaqa",
        "xudoyi", "nikoh", "beshik", "ma'raka", "marosim", "podarok",
    )),
]

CATEGORIES: list[Category] = [c for c, _ in _RULES] + [OTHER]

# Qisqa so'zlarga qo'shimchalar ("nonga", "go'shtga", "dorilar") ham mos kelsin.
_SUFFIXES = ("", "ga", "ka", "qa", "ni", "lar", "larga", "larni", "ning", "dan", "da", "li", "chi")

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g'", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ў": "o'", "ф": "f", "х": "x", "ҳ": "h",
    "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def normalize(text: str) -> str:
    """Kichik harf, kirill -> lotin, har xil apostroflar -> ' ."""
    text = text.casefold()
    text = "".join(_CYR.get(ch, ch) for ch in text)
    text = re.sub(r"[ʻʼ’‘`´]", "'", text)
    return re.sub(r"\s+", " ", text).strip()


def _word_matches(words: list[str], keyword: str) -> bool:
    for word in words:
        if word in (keyword + s for s in _SUFFIXES):
            return True
        if len(keyword) >= 5 and word.startswith(keyword):  # "benzinga", "kartoshkalar"
            return True
    return False


def categorize(name: str) -> Category:
    phrase = normalize(name)
    words = re.findall(r"[\w']+", phrase)
    # Avval ikki so'zli kalitlar: "suv puli" -> Kommunal (oddiy "suv" -> Oziq-ovqat emas).
    for category, keywords in _RULES:
        if any(" " in kw and kw in phrase for kw in keywords):
            return category
    for category, keywords in _RULES:
        if any(" " not in kw and _word_matches(words, kw) for kw in keywords):
            return category
    return OTHER
