"""A made-up invoice: parties, lines, sums, and how each language writes them.

Every company, address, VAT number and IBAN is generated (Faker for names and addresses, valid
check digits for identifiers); no real business is described. `make_invoice` draws one invoice
in one language; `layouts.py` writes it as HTML.
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cache

from faker import Faker

from invoice_extraction.fields import make_iban, make_vat
from invoice_extraction.locales import LOCALES

LANGUAGES = ("en", "pl", "de", "fr", "es", "lt")
FAKER_LOCALE = {
    "en": "en_GB",
    "pl": "pl_PL",
    "de": "de_DE",
    "fr": "fr_FR",
    "es": "es_ES",
    "lt": "lt_LT",
}
COUNTRY = {"en": "GB", "pl": "PL", "de": "DE", "fr": "FR", "es": "ES", "lt": "LT"}
CURRENCY = {"en": ("GBP", "£"), "pl": ("PLN", "zł"), "de": ("EUR", "€"), "fr": ("EUR", "€"),
            "es": ("EUR", "€"), "lt": ("EUR", "€")}  # fmt: skip
VAT_RATES = {"en": (20, 5, 0), "pl": (23, 8, 5), "de": (19, 7), "fr": (20, 10, 5.5),
             "es": (21, 10, 4), "lt": (21, 9, 5)}  # fmt: skip
CENT = Decimal("0.01")

ITEMS = {
    "en": ("Consulting, hours", "Office chair", "Toner cartridge", "Delivery", "Software licence, annual",
           "Website maintenance", "Printing, A4 leaflets", "Cleaning service", "Laptop stand",
           "Training workshop", "Courier service", "Desk lamp", "Cloud hosting, monthly"),
    "pl": ("Usługa doradcza, godz.", "Krzesło biurowe", "Toner do drukarki", "Transport",
           "Licencja oprogramowania, roczna", "Obsługa strony www", "Druk ulotek A4", "Sprzątanie biura",
           "Podstawka pod laptopa", "Szkolenie", "Usługa kurierska", "Lampka biurkowa", "Hosting, miesięczny"),
    "de": ("Beratung, Stunden", "Bürostuhl", "Tonerkartusche", "Versand", "Softwarelizenz, jährlich",
           "Wartung der Website", "Druck, Flyer A4", "Büroreinigung", "Laptopständer", "Schulung",
           "Kurierdienst", "Schreibtischlampe", "Cloud-Hosting, monatlich"),
    "fr": ("Conseil, heures", "Chaise de bureau", "Cartouche de toner", "Livraison",
           "Licence logicielle, annuelle", "Maintenance du site web", "Impression, flyers A4",
           "Nettoyage des bureaux", "Support pour ordinateur", "Formation", "Service de coursier",
           "Lampe de bureau", "Hébergement cloud, mensuel"),
    "es": ("Consultoría, horas", "Silla de oficina", "Cartucho de tóner", "Envío", "Licencia de software, anual",
           "Mantenimiento web", "Impresión, folletos A4", "Limpieza de oficinas", "Soporte para portátil",
           "Taller de formación", "Mensajería", "Lámpara de escritorio", "Alojamiento en la nube, mensual"),
    "lt": ("Konsultacijos, val.", "Biuro kėdė", "Spausdintuvo kasetė", "Pristatymas", "Programinės įrangos licencija",
           "Svetainės priežiūra", "Lankstinukų spauda A4", "Biuro valymas", "Nešiojamojo kompiuterio stovas",
           "Mokymai", "Kurjerio paslauga", "Stalinė lempa", "Debesų talpinimas, mėn."),
}  # fmt: skip

MONTHS = {
    "en": ("January February March April May June July August September October November December"),
    "pl": (
        "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia"
    ),
    "de": ("Januar Februar März April Mai Juni Juli August September Oktober November Dezember"),
    "fr": ("janvier février mars avril mai juin juillet août septembre octobre novembre décembre"),
    "es": (
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
    ),
    "lt": (
        "sausio vasario kovo balandžio gegužės birželio liepos rugpjūčio rugsėjo spalio lapkričio gruodžio"
    ),
}


ORGANISATIONS = {  # names that are not a person's or a brand's: what Faker's companies lack
    "en": ("{city} Housing Association", "{last} & Sons Ltd", "The {last} Partnership LLP", "{city} Community Trust",
           "{last} and {last2} Solicitors", "{city} Primary School", "St {last}'s Medical Practice"),
    "pl": ("Wspólnota Mieszkaniowa „{street}”", "Spółdzielnia Mieszkaniowa „{city}”", "Fundacja {last}",
           "{last} i {last2} sp. j.", "Przedsiębiorstwo Usługowe „{last}” Sp. z o.o.", "Szkoła Podstawowa nr {n} w {city}"),
    "de": ("Hausgemeinschaft {street} {n}", "{last} & {last2} GbR", "Wohnungsbaugenossenschaft {city} eG",
           "Stiftung {last}", "Praxis Dr. {last}", "{last} Haustechnik GmbH & Co. KG"),
    "fr": ("Syndicat des copropriétaires {street}", "{last} et Fils SARL", "Association {last}", "Cabinet {last} & Associés",
           "École {last}", "SCI {last}"),
    "es": ("Comunidad de Propietarios {street} {n}", "{last} y {last2} Abogados S.L.P.", "Fundación {last}",
           "Cooperativa {city} S. Coop.", "Talleres {last} S.L.", "Colegio {last}"),
    "lt": ("Daugiabučio namo savininkų bendrija „{street}“", "UAB „{last}“", "VšĮ „{city} centras“", "Asociacija „{last}“",
           "MB „{last} ir partneriai“", "{city} progimnazija"),
}  # fmt: skip


for _lang, _loc in LOCALES.items():  # the languages of locale_data/
    FAKER_LOCALE[_lang] = _loc["faker_locale"]
    COUNTRY[_lang] = _loc["country"]
    CURRENCY[_lang] = tuple(_loc["currency"])
    VAT_RATES[_lang] = tuple(_loc["vat_rates"])
    ITEMS[_lang] = tuple(_loc["items"])
    MONTHS[_lang] = " ".join(_loc["months"])
    ORGANISATIONS[_lang] = tuple(_loc["organisations"])
ALL_LANGUAGES = LANGUAGES + tuple(LOCALES)


def company(lang: str, rng: random.Random) -> str:
    """A company name: Faker's most of the time, an organisation's otherwise."""
    fake = faker(lang)
    fake.seed_instance(rng.getrandbits(32))
    if rng.random() < 0.65:
        return str(fake.company())
    template = rng.choice(ORGANISATIONS[lang])
    return template.format(
        city=fake.city(), last=fake.last_name(), last2=fake.last_name(),
        street=str(fake.street_name()), n=rng.randint(1, 120),
    )  # fmt: skip


@dataclass(frozen=True)
class Party:
    name: str
    address: tuple[str, ...]
    vat: str
    phone: str
    email: str


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: Decimal
    rate: Decimal  # VAT rate in percent

    @property
    def net(self) -> Decimal:
        return (self.unit_price * self.quantity).quantize(CENT, ROUND_HALF_UP)


@dataclass(frozen=True)
class Invoice:
    lang: str
    seller: Party
    buyer: Party
    number: str
    issued: dt.date
    due: dt.date
    lines: tuple[Line, ...]
    iban: str
    bic: str
    order_ref: str
    currency: str
    symbol: str

    @property
    def net(self) -> Decimal:
        return sum((ln.net for ln in self.lines), Decimal(0))

    def vat_by_rate(self) -> dict[Decimal, tuple[Decimal, Decimal]]:
        """{rate: (net, vat)} rounded per rate, as invoices print them."""
        out: dict[Decimal, tuple[Decimal, Decimal]] = {}
        for ln in self.lines:
            net = out.get(ln.rate, (Decimal(0), Decimal(0)))[0] + ln.net
            out[ln.rate] = (net, (net * ln.rate / 100).quantize(CENT, ROUND_HALF_UP))
        return out

    @property
    def vat(self) -> Decimal:
        return sum((v for _, v in self.vat_by_rate().values()), Decimal(0))

    @property
    def total(self) -> Decimal:
        return self.net + self.vat


@cache
def faker(lang: str) -> Faker:
    return Faker(FAKER_LOCALE[lang])


def _vat(country: str, rng: random.Random) -> str:
    if country == "UA":  # a Ukrainian tax number (IPN): twelve digits, no EU prefix
        return "".join(rng.choice("0123456789") for _ in range(12))
    return make_vat(country, rng)


def _party(lang: str, rng: random.Random, country: str | None = None) -> Party:
    fake = faker(lang)
    fake.seed_instance(rng.getrandbits(32))
    name = company(lang, rng)
    street = str(fake.street_address())
    city = f"{fake.postcode()} {fake.city()}"
    domain = "".join(ch for ch in name.lower() if ch.isalnum())[:12] or "firma"
    return Party(
        name=name,
        address=(street, city),
        vat=_vat(country or COUNTRY[lang], rng),
        phone=str(fake.phone_number()),
        email=f"{rng.choice(('office', 'billing', 'info', 'accounts'))}@{domain}.example",
    )


def make_invoice(lang: str, rng: random.Random) -> Invoice:
    """One invoice; the buyer is sometimes in another EU country, as cross-border invoices are."""
    currency, symbol = CURRENCY[lang]
    issued = dt.date(2025, 1, 1) + dt.timedelta(days=rng.randrange(700))
    rates = VAT_RATES[lang]
    lines = tuple(
        Line(
            description=rng.choice(ITEMS[lang]),
            quantity=rng.choice((1, 1, 1, 2, 3, 5, 10, 12, 20)),
            unit_price=Decimal(rng.choice((rng.uniform(1, 90), rng.uniform(50, 2500)))).quantize(
                CENT
            ),
            rate=Decimal(str(rates[0] if rng.random() < 0.8 else rng.choice(rates))),
        )
        for _ in range(rng.choice((1, 1, 2, 2, 3, 4, 6)))
    )
    # the first six languages draw among their own countries, so their sets do not depend on
    # which languages locale_data/ holds
    pool = [COUNTRY[k] for k in (LANGUAGES if lang in LANGUAGES else ALL_LANGUAGES)]
    buyer_country = COUNTRY[lang] if rng.random() < 0.8 else rng.choice(pool)
    prefix = rng.choice(("INV", "FV", "F", "RE", "FA", "FAC", ""))
    number = rng.choice(
        (
            f"{prefix}{rng.randint(1, 9999):04d}",
            f"{prefix or 'NR'}-{issued.year}-{rng.randint(1, 999):03d}",
            f"{rng.randint(1, 300)}/{issued.month:02d}/{issued.year}",
            f"{prefix}{issued.year}{issued.month:02d}{rng.randint(1, 99):02d}",
            f"{prefix} {issued.year}/{rng.randint(1, 9999)}".strip(),
        )
    )
    return Invoice(
        lang=lang,
        seller=_party(lang, rng),
        buyer=_party(lang, rng, buyer_country),
        number=number,
        issued=issued,
        due=issued + dt.timedelta(days=rng.choice((7, 14, 14, 21, 30, 30, 45, 60))),
        lines=lines,
        iban=make_iban(COUNTRY[lang], rng),
        bic="".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(4))
        + COUNTRY[lang]
        + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(2)),
        order_ref=f"{rng.choice(('PO', 'ORD', 'ZAM', 'B'))}-{rng.randint(10000, 99999)}",
        currency=currency,
        symbol=symbol,
    )


def money(x: Decimal, lang: str, style: int) -> str:
    """An amount as `lang` writes it; `style` picks among the usual group separators.

    The fifth style drops the cents of a whole amount ("1000"), as small businesses often do.
    """
    whole, frac = f"{x:.2f}".split(".")
    if style % 5 == 4 and frac == "00":
        return whole
    if lang in LOCALES:
        loc = LOCALES[lang]["money"]
        seps, point = (*loc["group"], ""), str(loc["point"])
    else:
        seps, point = SEPARATORS[lang], "." if lang == "en" else ","
    group = seps[style % len(seps)]
    digits = []
    for i, ch in enumerate(reversed(whole)):
        if i and i % 3 == 0:
            digits.append(group)
        digits.append(ch)
    return "".join(reversed(digits)) + point + frac


SEPARATORS = {
    "en": (",", ".", ""),
    "pl": ("\u00a0", " ", ""),
    "de": (".", ""),
    "fr": ("\u202f", " ", ""),
    "es": (".", ""),
    "lt": ("\u00a0", " ", ""),
}


def date(d: dt.date, lang: str, style: int) -> str:
    """A date as `lang` writes it; `style` picks among the common forms."""
    month = MONTHS[lang].split()[d.month - 1]
    if lang in LOCALES:
        templates: list[str] = LOCALES[lang]["dates"]
        return templates[style % len(templates)].format(
            d=d.day, dd=f"{d.day:02d}", m=d.month, mm=f"{d.month:02d}", yyyy=d.year,
            yy=f"{d.year % 100:02d}", month=month,
        )  # fmt: skip
    forms = {
        "en": (f"{d:%d/%m/%Y}", f"{d.day} {month} {d.year}", f"{d:%d %b %Y}", f"{d:%Y-%m-%d}"),
        "pl": (f"{d:%d.%m.%Y}", f"{d:%Y-%m-%d}", f"{d.day} {month} {d.year} r."),
        "de": (f"{d:%d.%m.%Y}", f"{d.day}. {month} {d.year}", f"{d:%d.%m.%y}"),
        "fr": (f"{d:%d/%m/%Y}", f"{d.day} {month} {d.year}", f"{d:%d.%m.%Y}"),
        "es": (f"{d:%d/%m/%Y}", f"{d.day} de {month} de {d.year}", f"{d:%d-%m-%Y}"),
        "lt": (f"{d:%Y-%m-%d}", f"{d:%Y.%m.%d}", f"{d.year} m. {month} {d.day} d."),
    }[lang]
    return forms[style % len(forms)]
