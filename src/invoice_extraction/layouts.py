"""Invoices as HTML, in six families of layout, every field value wrapped in `<span data-f>`.

The renderer (`scripts/render.mjs`) prints each page to PDF in Chrome and reads where every
`data-f` span landed, so the words pdf.js extracts can be labelled by position, not by guessing
which "1 230,00" on the page is the total. Each family varies the order of its blocks, the
wording, the fonts and the formats, and adds what invoices carry besides the fields: order
numbers, BIC, company registration numbers, line amounts, VAT per rate, phone and e-mail.
"""

from __future__ import annotations

import datetime as dt
import html
import random
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from invoice_extraction.invoice import Invoice, Party, date, money
from invoice_extraction.locales import LOCALES, words

WORDS: dict[str, dict[str, Any]] = {
    "en": dict(title=("INVOICE", "Invoice", "Tax invoice", "VAT invoice"), number=("Invoice no.", "Invoice number", "Invoice #", "No."),
               issued=("Invoice date", "Date", "Date of issue", "Issued"), due=("Due date", "Payment due", "Pay by"),
               seller=("From", "Seller", "Supplier"), buyer=("Bill to", "Invoice to", "Customer", "Buyer"),
               vat_id=("VAT No.", "VAT reg. no.", "VAT number"), net=("Subtotal", "Net total", "Total excl. VAT"),
               vat=("VAT", "VAT total", "Total VAT"), total=("Total", "Amount due", "Total due", "Balance due"),
               iban=("IBAN",), bic=("BIC", "SWIFT"), order=("PO number", "Your order", "Order ref."),
               qty=("Qty", "Quantity"), unit=("Unit price", "Rate"), amount=("Amount", "Net"), desc=("Description", "Item"),
               rate=("VAT %", "VAT rate"), reg=("Company no.", "Registered in England no."), phone=("Tel.", "Phone"),
               email=("Email",), bank=("Bank details", "Payment details"),
               pay="Please pay {total} {cur} by {due} to account {iban}.", thanks="Thank you for your business."),
    "pl": dict(title=("FAKTURA VAT", "Faktura", "Faktura VAT"), number=("Nr faktury", "Numer", "Faktura nr", "Nr"),
               issued=("Data wystawienia", "Data", "Wystawiono"), due=("Termin płatności", "Płatne do", "Zapłata do"),
               seller=("Sprzedawca", "Wystawca"), buyer=("Nabywca", "Odbiorca", "Kupujący"),
               vat_id=("NIP", "NIP UE"), net=("Wartość netto", "Razem netto", "Netto"),
               vat=("Kwota VAT", "VAT", "Razem VAT"), total=("Do zapłaty", "Razem brutto", "Wartość brutto", "Brutto"),
               iban=("Nr konta", "IBAN", "Rachunek"), bic=("SWIFT", "BIC"), order=("Zamówienie nr", "Nr zamówienia"),
               qty=("Ilość", "Il."), unit=("Cena jedn. netto", "Cena netto"), amount=("Wartość netto", "Netto"),
               desc=("Nazwa towaru lub usługi", "Opis"), rate=("Stawka VAT", "VAT %"), reg=("KRS", "REGON"),
               phone=("Tel.", "Telefon"), email=("E-mail",), bank=("Dane do przelewu", "Płatność"),
               pay="Prosimy o wpłatę {total} {cur} do {due} na rachunek {iban}.", thanks="Dziękujemy za współpracę."),
    "de": dict(title=("RECHNUNG", "Rechnung"), number=("Rechnungsnummer", "Rechnungs-Nr.", "Nr."),
               issued=("Rechnungsdatum", "Datum"), due=("Fällig am", "Zahlbar bis", "Zahlungsziel"),
               seller=("Absender", "Verkäufer"), buyer=("Rechnungsempfänger", "Kunde", "An"),
               vat_id=("USt-IdNr.", "USt-ID"), net=("Nettobetrag", "Summe netto", "Zwischensumme"),
               vat=("MwSt.", "Umsatzsteuer", "zzgl. MwSt."), total=("Gesamtbetrag", "Rechnungsbetrag", "Summe brutto", "Zu zahlen"),
               iban=("IBAN",), bic=("BIC",), order=("Bestellnummer", "Ihre Bestellung", "Auftrag"),
               qty=("Menge", "Anz."), unit=("Einzelpreis", "E-Preis"), amount=("Betrag", "Gesamt netto"),
               desc=("Beschreibung", "Leistung", "Artikel"), rate=("MwSt.-Satz", "USt %"), reg=("HRB", "Amtsgericht HRB"),
               phone=("Tel.", "Telefon"), email=("E-Mail",), bank=("Bankverbindung", "Zahlung"),
               pay="Bitte überweisen Sie {total} {cur} bis {due} auf das Konto {iban}.", thanks="Vielen Dank für Ihren Auftrag."),
    "fr": dict(title=("FACTURE", "Facture"), number=("Facture n°", "N° de facture", "Numéro"),
               issued=("Date de facture", "Date", "Émise le"), due=("Date d'échéance", "Échéance", "À régler avant le"),
               seller=("Émetteur", "Vendeur", "Fournisseur"), buyer=("Client", "Facturé à", "Destinataire"),
               vat_id=("N° TVA", "TVA intracommunautaire", "N° TVA intracom."), net=("Total HT", "Montant HT", "Sous-total HT"),
               vat=("TVA", "Total TVA", "Montant TVA"), total=("Total TTC", "Net à payer", "Montant TTC"),
               iban=("IBAN",), bic=("BIC",), order=("Bon de commande", "Votre commande", "Réf. commande"),
               qty=("Qté", "Quantité"), unit=("Prix unitaire HT", "PU HT"), amount=("Montant HT", "Total HT"),
               desc=("Désignation", "Description"), rate=("Taux TVA", "TVA %"), reg=("SIRET", "RCS"),
               phone=("Tél.", "Téléphone"), email=("E-mail", "Courriel"), bank=("Coordonnées bancaires", "Règlement"),
               pay="Merci de régler {total} {cur} avant le {due} sur le compte {iban}.", thanks="Merci de votre confiance."),
    "es": dict(title=("FACTURA", "Factura"), number=("Nº de factura", "Factura nº", "Número"),
               issued=("Fecha de emisión", "Fecha", "Fecha factura"), due=("Fecha de vencimiento", "Vencimiento", "Pagar antes de"),
               seller=("Emisor", "Proveedor", "Vendedor"), buyer=("Cliente", "Facturar a", "Destinatario"),
               vat_id=("NIF", "CIF", "NIF-IVA"), net=("Base imponible", "Subtotal", "Total sin IVA"),
               vat=("IVA", "Cuota IVA", "Total IVA"), total=("Total", "Total factura", "Importe total", "Total a pagar"),
               iban=("IBAN",), bic=("BIC", "SWIFT"), order=("Nº de pedido", "Su pedido", "Ref. pedido"),
               qty=("Cant.", "Cantidad"), unit=("Precio unitario", "Precio"), amount=("Importe", "Total"),
               desc=("Concepto", "Descripción"), rate=("% IVA", "Tipo IVA"), reg=("Registro Mercantil", "Inscrita en el R.M."),
               phone=("Tel.", "Teléfono"), email=("Email", "Correo"), bank=("Datos bancarios", "Forma de pago"),
               pay="Rogamos abonen {total} {cur} antes del {due} en la cuenta {iban}.", thanks="Gracias por su confianza."),
    "lt": dict(title=("PVM SĄSKAITA FAKTŪRA", "Sąskaita faktūra", "PVM sąskaita faktūra"), number=("Serija ir Nr.", "Sąskaitos Nr.", "Nr."),
               issued=("Išrašymo data", "Data"), due=("Apmokėti iki", "Mokėjimo terminas"),
               seller=("Pardavėjas", "Tiekėjas"), buyer=("Pirkėjas", "Gavėjas"),
               vat_id=("PVM kodas", "PVM mokėtojo kodas"), net=("Suma be PVM", "Iš viso be PVM"),
               vat=("PVM", "PVM suma"), total=("Iš viso su PVM", "Mokėti", "Bendra suma"),
               iban=("Sąskaita", "IBAN", "A/s"), bic=("SWIFT", "BIC"), order=("Užsakymo Nr.", "Užsakymas"),
               qty=("Kiekis", "Kiek."), unit=("Kaina", "Vnt. kaina"), amount=("Suma", "Suma be PVM"),
               desc=("Pavadinimas", "Prekė / paslauga"), rate=("PVM %", "PVM tarifas"), reg=("Įmonės kodas",),
               phone=("Tel.", "Telefonas"), email=("El. paštas",), bank=("Banko rekvizitai", "Mokėjimas"),
               pay="Prašome sumokėti {total} {cur} iki {due} į sąskaitą {iban}.", thanks="Dėkojame, kad renkatės mus."),
}  # fmt: skip

WORDS.update({lang: words(lang) for lang in LOCALES})

FONTS = ("Arial, sans-serif", "Georgia, serif", "'Times New Roman', serif", "Verdana, sans-serif",
         "'Courier New', monospace", "Helvetica, Arial, sans-serif", "'Trebuchet MS', sans-serif")  # fmt: skip


class Writer:
    """What one invoice's layout shares: the invoice, its random choices and its formats."""

    def __init__(self, inv: Invoice, rng: random.Random):
        self.inv, self.rng = inv, rng
        self.words = WORDS[inv.lang]
        self.money_style = rng.randrange(5)
        self.date_style = rng.randrange(4)
        self.colon = rng.choice((":", ":", ""))
        self.iban_spaced = rng.random() < 0.6
        self.vat_spaced = rng.random() < 0.3

    def w(self, key: str) -> str:
        return html.escape(self.rng.choice(self.words[key]))

    def label(self, key: str) -> str:
        return f"{self.w(key)}{self.colon}"

    @staticmethod
    def f(field: str, text: str) -> str:
        return f'<span data-f="{field}">{html.escape(text)}</span>'

    def money(self, x: Decimal) -> str:
        return money(x, self.inv.lang, self.money_style)

    def amount(self, field: str | None, x: Decimal) -> str:
        """An amount with its currency, the number alone in the field."""
        value = self.f(field, self.money(x)) if field else html.escape(self.money(x))
        cur = self.rng.choice((self.inv.symbol, self.inv.currency))
        before = self.inv.lang == "en" and cur == self.inv.symbol
        return f"{cur}{value}" if before else f"{value} {cur}"

    def date(self, field: str | None, d: dt.date) -> str:
        text = date(d, self.inv.lang, self.date_style)
        return self.f(field, text) if field else html.escape(text)

    def vat_id(self, field: str, v: str) -> str:
        if self.inv.lang == "pl" and v.startswith("PL") and self.rng.random() < 0.6:
            v = v[2:]  # a domestic Polish invoice writes the bare NIP
            if self.vat_spaced:
                v = f"{v[:3]}-{v[3:6]}-{v[6:8]}-{v[8:]}"
        elif self.vat_spaced:
            v = f"{v[:2]} {v[2:]}"
        return self.f(field, v)

    def iban(self) -> str:
        v = self.inv.iban
        if self.iban_spaced:
            v = " ".join(v[i : i + 4] for i in range(0, len(v), 4))
        return self.f("IBAN", v)

    def party(self, p: Party, name_field: str, vat_field: str, *, contact: bool) -> str:
        lines = [f"<strong>{self.f(name_field, p.name)}</strong>"]
        lines += [html.escape(a) for a in p.address]
        lines.append(f"{self.label('vat_id')} {self.vat_id(vat_field, p.vat)}")
        if contact:
            lines.append(f"{self.label('phone')} {html.escape(p.phone)}")
            lines.append(f"{self.label('email')} {html.escape(p.email)}")
        return "<br>".join(lines)

    def lines_table(self) -> str:
        head = [self.w("desc"), self.w("qty"), self.w("unit"), self.w("rate"), self.w("amount")]
        rows = "".join(
            f"<tr><td>{html.escape(ln.description)}</td><td class=n>{ln.quantity}</td>"
            f"<td class=n>{html.escape(self.money(ln.unit_price))}</td><td class=n>{ln.rate:g}%</td>"
            f"<td class=n>{html.escape(self.money(ln.net))}</td></tr>"
            for ln in self.inv.lines
        )
        head_html = "".join(f"<th>{h}</th>" for h in head)
        return f"<table class=lines><tr>{head_html}</tr>{rows}</table>"

    def totals(self) -> str:
        inv = self.inv
        rows = [
            f"<tr><td>{self.label('net')}</td><td class=n>{self.amount('NET', inv.net)}</td></tr>"
        ]
        by_rate = inv.vat_by_rate()
        if len(by_rate) > 1 or self.rng.random() < 0.3:
            for rate, (net, vat) in by_rate.items():
                rows.append(
                    f"<tr><td>{self.w('vat')} {rate:g}% ({html.escape(self.money(net))})</td>"
                    f"<td class=n>{html.escape(self.money(vat))}</td></tr>"
                )
        vat_label = self.label("vat")
        if (
            len(by_rate) == 1 and self.rng.random() < 0.5
        ):  # "VAT 23% (zł):", as many invoices write it
            rate = next(iter(by_rate))
            vat_label = f"{self.w('vat')} {rate:g}% ({html.escape(inv.symbol)}){self.colon}"
        rows.append(f"<tr><td>{vat_label}</td><td class=n>{self.amount('VAT', inv.vat)}</td></tr>")
        rows.append(
            f"<tr class=total><td>{self.label('total')}</td><td class=n>{self.amount('TOTAL', inv.total)}</td></tr>"
        )
        return f"<table class=totals>{''.join(rows)}</table>"

    def bank(self) -> str:
        inv = self.inv
        parts = [
            f"{self.label('iban')} {self.iban()}",
            f"{self.label('bic')} {html.escape(inv.bic)}",
        ]
        if self.rng.random() < 0.5:
            reg = f"{self.rng.randint(100000, 99999999)}"
            parts.append(f"{self.label('reg')} {reg}")
        return f"<p class=bank><b>{self.w('bank')}</b><br>{'<br>'.join(parts)}</p>"

    def meta(self, *, order: bool) -> list[tuple[str, str]]:
        inv = self.inv
        rows = [
            (self.label("number"), self.f("NUMBER", inv.number)),
            (self.label("issued"), self.date("ISSUE_DATE", inv.issued)),
            (self.label("due"), self.date("DUE_DATE", inv.due)),
        ]
        if order:
            rows.append((self.label("order"), html.escape(inv.order_ref)))
        rest = rows[1:]
        self.rng.shuffle(rest)  # the number stays first, the dates and the order number any order
        return [rows[0], *rest]

    def pay_sentence(self) -> str:
        inv = self.inv
        text = str(self.words["pay"])
        return (
            "<p>"
            + text.format(
                total=self.f("TOTAL", self.money(inv.total)),
                cur=inv.currency,
                due=self.date("DUE_DATE", inv.due),
                iban=self.iban(),
            )
            + "</p>"
        )


def classic(wr: Writer) -> str:
    inv = wr.inv
    meta = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in wr.meta(order=wr.rng.random() < 0.5)
    )
    return f"""
<div class=row><div>{wr.party(inv.seller, "SELLER", "SELLER_VAT", contact=True)}</div>
<div class=right><h1>{wr.w("title")}</h1><table class=meta>{meta}</table></div></div>
<div class=box><b>{wr.label("buyer")}</b><br>{wr.party(inv.buyer, "BUYER", "BUYER_VAT", contact=False)}</div>
{wr.lines_table()}{wr.totals()}{wr.bank()}<p class=small>{html.escape(str(wr.words["thanks"]))}</p>"""


def two_columns(wr: Writer) -> str:
    inv = wr.inv
    meta = " &nbsp; ".join(f"{k} {v}" for k, v in wr.meta(order=True))
    parties = [
        f"<div><b>{wr.label('seller')}</b><br>{wr.party(inv.seller, 'SELLER', 'SELLER_VAT', contact=True)}</div>",
        f"<div><b>{wr.label('buyer')}</b><br>{wr.party(inv.buyer, 'BUYER', 'BUYER_VAT', contact=False)}</div>",
    ]
    return f"""
<h1 class=center>{wr.w("title")}</h1><p class=center>{meta}</p>
<div class=row>{"".join(parties)}</div>
{wr.lines_table()}{wr.totals()}{wr.bank()}"""


def letter(wr: Writer) -> str:
    inv = wr.inv
    meta = "<br>".join(f"{k} {v}" for k, v in wr.meta(order=wr.rng.random() < 0.7))
    seller = (
        f"<p class=center><span class=big>{wr.f('SELLER', inv.seller.name)}</span><br>"
        f"{html.escape(' · '.join(inv.seller.address))} · {wr.label('vat_id')} "
        f"{wr.vat_id('SELLER_VAT', inv.seller.vat)}</p>"
    )
    return f"""{seller}
<div class=row><div>{wr.party(inv.buyer, "BUYER", "BUYER_VAT", contact=False)}</div><div class=right>{meta}</div></div>
<h2>{wr.w("title")}</h2>{wr.lines_table()}{wr.totals()}{wr.pay_sentence()}
<p class=small>{html.escape(inv.seller.phone)} · {html.escape(inv.seller.email)} · {wr.label("bic")} {html.escape(inv.bic)}</p>"""


def grid(wr: Writer) -> str:
    inv = wr.inv
    rows = [
        (
            wr.label("seller"),
            wr.party(inv.seller, "SELLER", "SELLER_VAT", contact=wr.rng.random() < 0.5),
        )
    ]
    rows.append((wr.label("buyer"), wr.party(inv.buyer, "BUYER", "BUYER_VAT", contact=False)))
    rows += wr.meta(order=True)
    rows.append((wr.label("iban"), wr.iban()))
    body = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    return f"""<h1>{wr.w("title")}</h1><table class=grid>{body}</table>{wr.lines_table()}{wr.totals()}"""


def simple(wr: Writer) -> str:
    inv = wr.inv
    meta = "<br>".join(f"{k} {v}" for k, v in wr.meta(order=False))
    return f"""<h2>{wr.f("SELLER", inv.seller.name)}</h2>
<p>{html.escape(", ".join(inv.seller.address))}<br>{wr.label("vat_id")} {wr.vat_id("SELLER_VAT", inv.seller.vat)}</p>
<p><b>{wr.w("title")}</b><br>{meta}</p>
<p>{wr.label("buyer")} {wr.f("BUYER", inv.buyer.name)}, {html.escape(", ".join(inv.buyer.address))}<br>
{wr.label("vat_id")} {wr.vat_id("BUYER_VAT", inv.buyer.vat)}</p>
{wr.lines_table()}{wr.totals()}<p>{wr.label("iban")} {wr.iban()}</p>"""


def table(wr: Writer) -> str:
    """Labels in cells of their own, two pairs a row; the seller's details in a footer."""
    inv = wr.inv
    pairs = [
        (wr.label("seller"), wr.f("SELLER", inv.seller.name)),
        (wr.label("vat_id"), wr.vat_id("SELLER_VAT", inv.seller.vat)),
        (wr.label("buyer"), wr.f("BUYER", inv.buyer.name)),
        (wr.label("vat_id"), wr.vat_id("BUYER_VAT", inv.buyer.vat)),
        *wr.meta(order=wr.rng.random() < 0.5),
        (wr.label("iban"), wr.iban()),
    ]
    if len(pairs) % 2:
        pairs.append(("", ""))
    rows = "".join(
        f"<tr><th>{a}</th><td>{b}</td><th>{c}</th><td>{d}</td></tr>"
        for (a, b), (c, d) in zip(pairs[::2], pairs[1::2], strict=True)
    )
    seller = inv.seller
    footer = " · ".join(
        html.escape(x) for x in (seller.name, *seller.address, seller.phone, seller.email)
    )
    return f"""<h1>{wr.w("title")}</h1><table class=grid>{rows}</table>
{wr.lines_table()}{wr.totals()}<p class=small>{footer}</p>"""


LAYOUTS: dict[str, Callable[[Writer], str]] = {
    "table": table,
    "classic": classic,
    "two_columns": two_columns,
    "letter": letter,
    "grid": grid,
    "simple": simple,
}

CSS = """
@page {{ size: A4; margin: 16mm 14mm; }}
body {{ font-family: {font}; font-size: {size}px; color: #111; line-height: 1.35; }}
h1 {{ font-size: {h1}px; margin: 0 0 8px; }} h2 {{ font-size: {h2}px; }}
.row {{ display: flex; justify-content: space-between; gap: 24px; margin-bottom: 16px; }}
.row > div {{ flex: 1; }} .right {{ text-align: {align}; }} .center {{ text-align: center; }}
.box {{ border: 1px solid #999; padding: 8px; margin: 12px 0; width: 55%; }}
table {{ border-collapse: collapse; }} .lines {{ width: 100%; margin: 12px 0; }}
.lines th, .lines td {{ border-bottom: 1px solid #ccc; padding: 4px; text-align: left; }}
.n {{ text-align: right; }} .totals {{ margin-left: auto; min-width: 45%; }}
.totals td {{ padding: 3px 6px; }} .total td {{ font-weight: bold; border-top: 2px solid #111; }}
.grid th {{ text-align: left; vertical-align: top; padding: 4px 12px 4px 0; }}
.grid td {{ padding: 4px 16px 4px 0; }} .small {{ font-size: 0.85em; color: #444; }}
.big {{ font-size: 1.6em; font-weight: bold; }} .bank {{ margin-top: 16px; }}
"""


def render_html(inv: Invoice, layout: str, rng: random.Random) -> str:
    wr = Writer(inv, rng)
    css = CSS.format(
        font=rng.choice(FONTS),
        size=rng.choice((11, 12, 13)),
        h1=rng.choice((20, 24, 28)),
        h2=rng.choice((16, 18)),
        align=rng.choice(("right", "left")),
    )
    body = LAYOUTS[layout](wr)
    return f'<!doctype html><html lang="{inv.lang}"><meta charset="utf-8"><style>{css}</style><body>{body}</body></html>'
