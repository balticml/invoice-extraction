"""Invoices laid out from blocks drawn at random, so no two share a layout.

The six families in `layouts.py` teach the model six layouts; a layout it never saw was read about
one field in three wrong. Here every invoice picks its own blocks, their order and columns, how
each block pairs labels with values (beside, above, in a header row, inline, as "Name: ..."
lines), its wording, and what else it prints that looks like a field: delivery and order dates,
customer and order numbers, tax and register numbers, a delivery address, line sums before a
discount, payment terms with an early-payment date, a footer that repeats the seller, a second
page. Fields are sometimes missing (no due date, no buyer VAT number, a tax number in place of a
VAT number, no IBAN), so the model learns to leave them out. A value printed twice is marked both
times; what only looks like a field is never marked.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import html
import random
from decimal import Decimal

from invoice_extraction.invoice import Invoice, Line, Party, faker
from invoice_extraction.layouts import FONTS, Writer
from invoice_extraction.locales import LOCALES, extra

EXTRA: dict[str, dict[str, tuple[str, ...]]] = {
    "en": dict(title=("Invoice", "INVOICE", "Tax Invoice", "Commercial invoice", "Sales invoice"),
               number=("Invoice No", "Inv. no.", "Invoice number", "Document no.", "Invoice ref."),
               issued=("Invoice date", "Issue date", "Dated", "Date issued", "Document date"),
               due=("Due date", "Due", "Payment due date", "Please pay by", "Payable by"),
               seller=("Vendor", "Issued by", "Supplier", "From"), buyer=("Billed to", "Client", "Sold to", "Customer"),
               net=("Net amount", "Total net", "Taxable amount", "Subtotal (excl. VAT)", "Net"),
               vat=("VAT amount", "Tax", "VAT"), total=("Grand total", "Invoice total", "Total incl. VAT",
               "Total payable", "Amount payable", "TOTAL"),
               delivery=("Delivery date", "Date of supply", "Service date", "Shipped"), order_date=("Order date",),
               customer=("Customer no.", "Account no.", "Customer ID"), note=("Delivery note", "Despatch note no."),
               tax_no=("Company no.", "Registration no.", "EORI"), ship=("Ship to", "Delivery address", "Deliver to"),
               page=("Page {a} of {b}",), terms=("Payment terms: {d} days net", "Terms: {d} days", "Net {d}"),
               early=("{p}% discount if paid by {date}",), method=("Payment method: bank transfer",),
               paid=("Paid", "Amount paid"), lines_sum=("Items total", "Line total"),
               discount=("Discount", "Loyalty discount"), contact=("Contact", "Attn."), bank_name=("Bank",),
               of=("dated", "of"), pos=("No.", "#"), gross=("Gross", "Total"), vat_amt=("VAT", "Tax"),
               reverse=("Reverse charge: VAT to be accounted for by the recipient",),
               words=("Amount in words",)),
    "pl": dict(title=("Faktura VAT", "FAKTURA", "Faktura", "Faktura VAT oryginał"),
               number=("Faktura VAT nr", "Nr dokumentu", "Numer faktury", "Nr"),
               issued=("Data wystawienia", "Data wystawienia faktury", "Wystawiono dnia", "Dnia"),
               due=("Termin płatności", "Termin zapłaty", "Zapłata do", "Płatne do dnia"),
               seller=("Sprzedawca", "Sprzedający", "Dostawca", "Wystawca"), buyer=("Nabywca", "Kupujący", "Klient"),
               net=("Razem netto", "Suma netto", "Wartość netto", "Netto"),
               vat=("Kwota VAT", "Razem VAT", "VAT", "Podatek VAT"), total=("Do zapłaty", "Razem do zapłaty",
               "Kwota do zapłaty", "Wartość brutto", "Ogółem brutto", "Razem brutto"),
               delivery=("Data sprzedaży", "Data dostawy", "Data wykonania usługi", "Data dokonania dostawy"),
               order_date=("Data zamówienia",), customer=("Nr klienta", "Kod klienta"), note=("WZ nr", "Dokument WZ"),
               tax_no=("REGON", "KRS", "BDO"), ship=("Odbiorca", "Adres dostawy", "Miejsce dostawy"),
               page=("Strona {a} z {b}", "str. {a}/{b}"), terms=("Termin płatności: {d} dni", "Płatność: przelew {d} dni"),
               early=("Skonto {p}% przy zapłacie do {date}",), method=("Sposób zapłaty: przelew", "Forma płatności: przelew"),
               paid=("Zapłacono", "Wpłacono"), lines_sum=("Suma pozycji", "Razem pozycje"),
               discount=("Rabat", "Upust"), contact=("Osoba kontaktowa", "Wystawił"), bank_name=("Bank",),
               of=("z dnia", "z"), pos=("Lp.", "L.p."), gross=("Brutto", "Wartość brutto"), vat_amt=("Kwota VAT", "VAT"),
               reverse=("Odwrotne obciążenie",), words=("Słownie",)),
    "de": dict(title=("Rechnung", "RECHNUNG", "Handelsrechnung", "Rechnung (Original)"),
               number=("Rechnung Nr.", "Rechnungsnummer", "Beleg-Nr.", "Belegnummer", "Rechnungs-Nr."),
               issued=("Rechnungsdatum", "Belegdatum", "Ausstellungsdatum", "Datum"),
               due=("Fälligkeit", "Fällig am", "Zahlbar bis", "Fälligkeitsdatum"),
               seller=("Verkäufer", "Rechnungssteller", "Lieferant", "Absender"),
               buyer=("Käufer", "Rechnungsempfänger", "Leistungsempfänger", "Kunde", "Auftraggeber"),
               net=("Nettobetrag", "Summe netto", "Rechnungssumme ohne USt.", "Nettosumme", "Gesamt netto"),
               vat=("MwSt.", "USt.", "Steuerbetrag", "Umsatzsteuer", "zzgl. USt."),
               total=("Gesamtbetrag", "Bruttosumme", "Zahlbetrag", "Endbetrag", "Rechnungsbetrag", "Summe brutto"),
               delivery=("Liefer- und Leistungsdatum", "Lieferdatum", "Leistungsdatum", "Leistungszeitraum"),
               order_date=("Bestelldatum", "Auftragsdatum"), customer=("Kundennummer", "Kunden-Nr.", "Debitor"),
               note=("Lieferschein-Nr.", "Lieferschein"), tax_no=("Steuernummer", "St.-Nr.", "HRB", "Amtsgericht"),
               ship=("Lieferanschrift", "Lieferadresse", "Warenempfänger"), page=("Seite {a} von {b}", "Seite {a}/{b}"),
               terms=("Zahlbar innerhalb {d} Tagen ohne Abzug", "Zahlungsziel: {d} Tage netto"),
               early=("Bei Zahlung bis {date} {p}% Skonto", "{p}% Skonto bis {date}"),
               method=("Zahlungsart: Überweisung",), paid=("Bereits bezahlt", "Anzahlung"),
               lines_sum=("Positionssumme", "Warenwert", "Zwischensumme"), discount=("Rabatt", "Nachlass"),
               contact=("Ansprechpartner", "Bearbeiter"), bank_name=("Bank", "Kreditinstitut"),
               of=("vom",), pos=("Pos.", "Pos"), gross=("Brutto", "Gesamt"), vat_amt=("USt.", "MwSt."),
               reverse=("Steuerschuldnerschaft des Leistungsempfängers",), words=("In Worten",)),
    "fr": dict(title=("Facture", "FACTURE", "Facture commerciale", "Facture originale"),
               number=("Facture N°", "N° facture", "Numéro de facture", "Réf. facture", "N°"),
               issued=("Date de facture", "Date d'émission", "Émise le", "Date"),
               due=("Date d'échéance", "Échéance", "À payer avant le", "Date limite de paiement"),
               seller=("Vendeur", "Émetteur", "Fournisseur", "Prestataire"), buyer=("Client", "Acheteur", "Facturé à", "Adressé à"),
               net=("Total HT", "Montant HT", "Total hors taxes", "Base HT"), vat=("TVA", "Total TVA", "Montant TVA"),
               total=("Total TTC", "Net à payer", "Montant TTC", "Total à payer", "Montant total TTC"),
               delivery=("Date de livraison", "Date de prestation", "Livré le"), order_date=("Date de commande",),
               customer=("N° client", "Code client", "Réf. client"), note=("Bon de livraison n°", "BL n°"),
               tax_no=("SIRET", "SIREN", "Code APE", "RCS"), ship=("Adresse de livraison", "Livrer à"),
               page=("Page {a} / {b}", "Page {a} sur {b}"), terms=("Paiement à {d} jours", "Conditions : {d} jours net"),
               early=("Escompte {p}% pour paiement avant le {date}",), method=("Mode de règlement : virement",),
               paid=("Acompte versé", "Déjà réglé"), lines_sum=("Total des lignes", "Sous-total"),
               discount=("Remise", "Remise commerciale"), contact=("Contact", "Votre interlocuteur"),
               bank_name=("Banque", "Domiciliation"), of=("du",), pos=("N°", "Réf."), gross=("TTC", "Montant TTC"),
               vat_amt=("TVA", "Montant TVA"), reverse=("Autoliquidation",), words=("Arrêtée la présente facture à",)),
    "es": dict(title=("Factura", "FACTURA", "Factura ordinaria", "Factura comercial"),
               number=("Factura nº", "Nº factura", "Número de factura", "Nº", "Serie y número"),
               issued=("Fecha de factura", "Fecha de emisión", "Fecha de expedición", "Fecha"),
               due=("Vencimiento", "Fecha de vencimiento", "Pagar antes del", "Fecha de pago"),
               seller=("Emisor", "Proveedor", "Vendedor", "Datos del emisor"),
               buyer=("Cliente", "Comprador", "Destinatario", "Datos del cliente", "Facturar a"),
               net=("Base imponible", "Subtotal", "Total sin IVA", "Importe neto"), vat=("IVA", "Cuota IVA", "Total IVA"),
               total=("Total", "Total factura", "Importe total", "Total a pagar", "TOTAL"),
               delivery=("Fecha de entrega", "Fecha de operación", "Fecha del servicio"), order_date=("Fecha de pedido",),
               customer=("Nº cliente", "Código cliente"), note=("Albarán nº", "Albarán"),
               tax_no=("Reg. Mercantil", "Inscrita en el Registro Mercantil"), ship=("Dirección de entrega", "Enviar a"),
               page=("Página {a} de {b}", "Pág. {a}/{b}"), terms=("Forma de pago: transferencia a {d} días", "Pago a {d} días"),
               early=("Descuento del {p}% si paga antes del {date}",), method=("Forma de pago: transferencia",),
               paid=("Entregado a cuenta", "Pagado"), lines_sum=("Suma de líneas", "Importe bruto"),
               discount=("Descuento", "Dto."), contact=("Contacto", "Atendido por"), bank_name=("Banco", "Entidad"),
               of=("de fecha", "del"), pos=("Ref.", "Nº"), gross=("Total", "Importe"), vat_amt=("Cuota", "IVA"),
               reverse=("Inversión del sujeto pasivo",), words=("Son",)),
    "lt": dict(title=("PVM sąskaita faktūra", "SĄSKAITA FAKTŪRA", "PVM SĄSKAITA FAKTŪRA", "Sąskaita faktūra"),
               number=("Serija ir Nr.", "Sąskaitos Nr.", "Dokumento Nr.", "Nr."),
               issued=("Išrašymo data", "Data", "Išrašyta"), due=("Apmokėti iki", "Mokėjimo terminas", "Apmokėjimo data"),
               seller=("Pardavėjas", "Tiekėjas", "Paslaugų teikėjas"), buyer=("Pirkėjas", "Klientas", "Užsakovas", "Gavėjas"),
               net=("Suma be PVM", "Iš viso be PVM", "Apmokestinamoji vertė"), vat=("PVM", "PVM suma", "PVM iš viso"),
               total=("Iš viso su PVM", "Mokėti", "Bendra suma", "Iš viso mokėti", "Suma su PVM"),
               delivery=("Pristatymo data", "Paslaugų suteikimo data", "Prekių išsiuntimo data"), order_date=("Užsakymo data",),
               customer=("Kliento kodas", "Kliento Nr."), note=("Važtaraštis Nr.", "Važtaraštis"),
               tax_no=("Įmonės kodas", "Registro kodas"), ship=("Pristatymo adresas", "Prekių gavėjas"),
               page=("Puslapis {a} iš {b}", "{a} psl. iš {b}"), terms=("Apmokėti per {d} d.", "Mokėjimo sąlygos: {d} d."),
               early=("{p}% nuolaida, jei apmokėsite iki {date}",), method=("Mokėjimo būdas: pavedimu",),
               paid=("Apmokėta", "Avansas"), lines_sum=("Prekių suma", "Iš viso eilučių"),
               discount=("Nuolaida",), contact=("Kontaktinis asmuo", "Sąskaitą išrašė"), bank_name=("Bankas",),
               of=("",), pos=("Eil. Nr.", "Nr."), gross=("Suma su PVM", "Iš viso"), vat_amt=("PVM", "PVM suma"),
               reverse=("Atvirkštinis apmokestinimas",), words=("Suma žodžiais",)),
}  # fmt: skip
EXTRA.update({lang: extra(lang) for lang in LOCALES})
# "From" and "To" as invoicing programs head the two parties, often in a row of their own
FROM_TO = {"en": ("From", "To"), "pl": ("Od", "Do"), "de": ("Von", "An"), "fr": ("De", "À"),
           "es": ("De", "Para"), "lt": ("Nuo", "Kam"), "it": ("Da", "A"), "pt": ("De", "Para"),
           "nl": ("Van", "Aan"), "sv": ("Från", "Till"), "da": ("Fra", "Til"), "no": ("Fra", "Til"),
           "cs": ("Od", "Komu"), "sk": ("Od", "Komu"), "hu": ("Feladó", "Címzett"),
           "ro": ("De la", "Către"), "hr": ("Od", "Za"), "sl": ("Od", "Za"),
           "fi": ("Lähettäjä", "Vastaanottaja"), "et": ("Saatja", "Saaja"), "lv": ("No", "Kam"),
           "bg": ("От", "До"), "el": ("Από", "Προς"), "uk": ("Від", "Кому")}  # fmt: skip
for _lang, (_from, _to) in FROM_TO.items():
    EXTRA[_lang] = {**EXTRA[_lang], "seller": (*EXTRA[_lang]["seller"], _from, _from),
                    "buyer": (*EXTRA[_lang]["buyer"], _to, _to)}  # fmt: skip
ENGLISH = {"title": "Invoice", "number": "Invoice no.", "issued": "Date of issue", "due": "Due date",
           "seller": "Seller", "buyer": "Buyer", "net": "Net", "vat": "VAT", "total": "Total",
           "delivery": "Date of supply", "iban": "IBAN", "vat_id": "VAT ID"}  # fmt: skip


def money_words(x: Decimal) -> str:
    """Not the amount spelled out (that needs a grammar per language): digits, as some print it."""
    whole, frac = f"{x:.2f}".split(".")
    return f"{whole} {frac}/100"


class Composer(Writer):
    """One invoice's random layout: blocks, their arrangement, and how labels meet values."""

    def __init__(self, inv: Invoice, rng: random.Random):
        super().__init__(inv, rng)
        lang = inv.lang
        self.extra = EXTRA[lang]
        self.upper = rng.random() < 0.15
        self.bilingual = lang != "en" and rng.random() < 0.12
        self.colon = rng.choice((":", ":", ":", "", " :" if lang == "fr" else ":"))
        r = rng.random
        self.has_due = r() < 0.75
        self.has_seller_vat = r() < 0.9
        self.has_buyer_vat = r() < 0.7
        self.has_iban = r() < 0.85
        self.repeat_seller = r() < 0.45  # in the footer
        self.repeat_iban = self.repeat_seller and r() < 0.6
        fake = faker(lang)
        fake.seed_instance(rng.getrandbits(32))
        self.person = str(fake.name())
        self.street = str(fake.street_address())
        self.city = f"{fake.postcode()} {fake.city()}"
        self.bank_name = (
            f"{fake.last_name()} {rng.choice(('Bank', 'Banka', 'Banque', 'Banco', 'Bankas'))}"
        )
        self.site = f"www.{inv.seller.email.split('@')[1]}"

        def days(lo: int, hi: int) -> dt.date:
            return inv.issued + dt.timedelta(days=rng.randint(lo, hi))

        self.delivery = days(-20, 0) if r() < 0.7 else inv.issued
        self.order_date = days(-40, -3)
        self.early = days(3, 10)
        self.customer_no = rng.choice((f"{rng.randint(1000, 999999)}", f"K{rng.randint(100, 99999)}",
                                       f"C-{rng.randint(1000, 9999)}", f"GE{rng.randint(1000000, 9999999)}"))  # fmt: skip
        self.note_no = f"{rng.choice(('WZ', 'LS', 'DN', 'BL', ''))}{rng.randint(1000, 99999)}"
        self.tax_no = rng.choice((f"{rng.randint(100, 999)}/{rng.randint(100, 999)}/{rng.randint(10000, 99999)}",
                                  f"{rng.randint(100000000, 999999999)}", f"{rng.randint(10**13, 10**14 - 1)}",
                                  f"HRB {rng.randint(1000, 99999)}"))  # fmt: skip
        self.gln = f"{rng.randint(10**12, 10**13 - 1)}"

    def money(self, x: Decimal) -> str:
        return ("-" if x < 0 else "") + super().money(abs(x))

    # -- words ---------------------------------------------------------------------------------

    def w(self, key: str) -> str:
        options = tuple(self.extra.get(key, ())) + tuple(self.words.get(key, ()))
        text = self.rng.choice(options)
        if self.bilingual and key in ENGLISH and self.rng.random() < 0.7:
            text = f"{text} / {ENGLISH[key]}"
        if self.upper:
            text = text.upper()
        return html.escape(text)

    def label(self, key: str) -> str:
        return f"{self.w(key)}{self.colon}"

    def phrase(self, key: str, **kw: str) -> str:
        """A sentence from `EXTRA` with values (already HTML) put in."""
        text = html.escape(self.rng.choice(self.extra[key]))
        return text.format(**kw)

    def d(self, d: dt.date) -> str:
        return self.date(None, d)

    # -- label-value pairs ---------------------------------------------------------------------

    def pairs(self, rows: list[tuple[str, str]], style: int | None = None) -> str:
        """Labels with their values: beside, in a table, above, in a header row, or inline."""
        rows = [r for r in rows if r[1]]
        style = self.rng.randrange(6) if style is None else style
        self.last_style = style
        if style == 0:
            return "<br>".join(f"{k} {v}" for k, v in rows)
        if style == 1:
            body = "".join(f"<tr><td class=k>{k}</td><td>{v}</td></tr>" for k, v in rows)
            return f"<table class=kv>{body}</table>"
        if style == 2:  # label small above its value, side by side
            cells = "".join(
                f"<div class=stack><span class=lab>{k}</span><br>{v}</div>" for k, v in rows
            )
            return f"<div class=flow>{cells}</div>"
        if style == 3:  # header rows of labels, each over a row of values, four at most a row
            out = ""
            for i in range(0, len(rows), 4):
                head = "".join(f"<th>{k}</th>" for k, _ in rows[i : i + 4])
                vals = "".join(f"<td>{v}</td>" for _, v in rows[i : i + 4])
                out += f"<table class=hdr><tr>{head}</tr><tr>{vals}</tr></table>"
            return out
        if style == 4:
            sep = self.rng.choice((" · ", " | ", ", ", " &nbsp; "))
            return sep.join(f"{k} {v}" for k, v in rows)
        body = "".join(f"<tr><td class=k>{k}</td><td class=n>{v}</td></tr>" for k, v in rows)
        return f"<table class=kv style='margin-left:auto'>{body}</table>"

    # -- blocks --------------------------------------------------------------------------------

    def title_line(self) -> tuple[str, bool, bool]:
        """The title, sometimes with the number and the date in it ("Rechnung Nr. 7 vom ...")."""
        inv, r = self.inv, self.rng.random()
        t = self.w("title")
        if r < 0.35:
            no = (
                self.rng.choice(("Nr.", "No.", "nr", "N°", "nº", "#"))
                if r < 0.2
                else self.w("number")
            )
            text = f"{t} {no} {self.f('NUMBER', inv.number)}"
            if self.rng.random() < 0.6:
                of = html.escape(self.rng.choice(self.extra["of"]))
                return f"{text} {of} {self.date('ISSUE_DATE', inv.issued)}", True, True
            return text, True, False
        return t, False, False

    def meta_block(self, number_shown: bool, date_shown: bool) -> str:
        inv, r = self.inv, self.rng.random
        rows: list[tuple[str, str]] = []
        if not number_shown or r() < 0.3:
            rows.append((self.label("number"), self.f("NUMBER", inv.number)))
        if not date_shown or r() < 0.3:
            rows.append((self.label("issued"), self.date("ISSUE_DATE", inv.issued)))
        extra = []
        if r() < 0.6:
            extra.append((self.label("delivery"), self.d(self.delivery)))
        if r() < 0.35:
            extra.append((self.label("customer"), html.escape(self.customer_no)))
        if r() < 0.35:
            extra.append((self.label("order"), html.escape(inv.order_ref)))
        if r() < 0.2:
            extra.append((self.label("order_date"), self.d(self.order_date)))
        if r() < 0.2:
            extra.append((self.label("note"), html.escape(self.note_no)))
        if self.has_due and r() < 0.6:
            extra.append((self.label("due"), self.date("DUE_DATE", inv.due)))
            self.due_shown = True
        rows += extra
        self.rng.shuffle(rows)
        return self.pairs(rows)

    def software_lines(self) -> str:
        """What a program prints above an invoice it renders: its version and date, a standard."""
        r, d = self.rng, self.inv.issued + dt.timedelta(days=self.rng.randint(-400, 60))
        of = r.choice(self.extra["of"]) or "-"
        lines = [
            f"{r.choice(('Stylesheet-Version', 'Version', 'Viewer', 'Renderer', 'Template'))}: "
            f"{r.randint(1, 4)}.{r.randint(0, 9)} {html.escape(of)} {self.d(d)}",
            r.choice(("Profil EN16931", "Profile: EN 16931", "Factur-X BASIC", "ZUGFeRD 2.1 COMFORT",
                      "XRechnung 3.0", "UBL 2.1", "Peppol BIS Billing 3.0")),
            f"{r.choice(('Printed', 'Generated', 'Erstellt', 'Wydruk', 'Imprimé le'))}: "
            f"{self.d(d)} {r.randint(0, 23):02d}:{r.randint(0, 59):02d}",
        ]  # fmt: skip
        r.shuffle(lines)
        return f"<div class=small>{'<br>'.join(lines[: r.randint(1, 3)])}</div>"

    def party_block(self, p: Party, who: str, with_heading: bool = True) -> str:
        """A seller or a buyer: a heading or none, then name, address and numbers, in a style."""
        inv, r = self.inv, self.rng.random
        name_f, vat_f = ("SELLER", "SELLER_VAT") if who == "seller" else ("BUYER", "BUYER_VAT")
        has_vat = self.has_seller_vat if who == "seller" else self.has_buyer_vat
        heading = self.label(who) if with_heading and r() < 0.85 else ""
        ids: list[tuple[str, str]] = []
        if has_vat:
            ids.append((self.label("vat_id"), self.vat_id(vat_f, p.vat)))
        if who == "seller" and (r() < 0.4 or not has_vat):
            ids.append((self.label("tax_no"), html.escape(self.tax_no)))
        if who == "buyer" and r() < 0.3:
            ids.append((self.label("customer"), html.escape(self.customer_no)))
        if r() < 0.15:
            ids.append(("GLN" + self.colon, self.gln))
        if r() < 0.4:
            ids.append((self.label("phone"), html.escape(p.phone)))
        if r() < 0.3:
            ids.append((self.label("email"), html.escape(p.email)))
        self.rng.shuffle(ids)
        name = self.f(name_f, p.name)
        style = self.rng.randrange(4)
        if style == 0:  # heading, bold name, address lines, numbers
            lines = [f"<b>{name}</b>", *map(html.escape, p.address)] + [f"{k} {v}" for k, v in ids]
            body = "<br>".join(lines)
            return f"<div class=party>{f'<div class=lab>{heading}</div>' if heading else ''}{body}</div>"
        if style == 1:  # "Name: ..." lines under a heading
            rows = [
                (
                    "Name" + self.colon if inv.lang in ("en", "de") else self.w(who) + self.colon,
                    name,
                )
            ]
            rows += [(self.rng.choice(("Anschrift", "Address", "Adres", "Adresse", "Dirección", "Adresas"))
                      + self.colon, "<br>".join(map(html.escape, p.address)))]  # fmt: skip
            rows += ids
            return f"<div class=party><b>{heading}</b>{self.pairs(rows, self.rng.choice((0, 1)))}</div>"
        if style == 2:  # one paragraph
            ids_text = ", ".join(f"{k} {v}" for k, v in ids)
            body = (
                f"{name}, {html.escape(', '.join(p.address))}{', ' + ids_text if ids_text else ''}"
            )
            return f"<p class=party>{heading + ' ' if heading else ''}{body}</p>"
        lines = [f"<b>{name}</b>", *map(html.escape, p.address)] + [f"{k} {v}" for k, v in ids]
        return f"<div class='party box'>{f'<b>{heading}</b><br>' if heading else ''}{'<br>'.join(lines)}</div>"

    def letterhead(self) -> str:
        """The seller as a letterhead: a big name, the address on one line."""
        s = self.inv.seller
        bits = [html.escape(" · ".join(s.address))]
        if self.has_seller_vat and self.rng.random() < 0.6:
            bits.append(f"{self.label('vat_id')} {self.vat_id('SELLER_VAT', s.vat)}")
        if self.rng.random() < 0.5:
            bits.append(html.escape(self.site))
        return f"<div class=head><span class=big>{self.f('SELLER', s.name)}</span><br><span class=small>{' · '.join(bits)}</span></div>"

    def ship_block(self) -> str:
        lines = [html.escape(self.person), html.escape(self.street), html.escape(self.city)]
        return (
            f"<div class=party><div class=lab>{self.label('ship')}</div>{'<br>'.join(lines)}</div>"
        )

    def lines_table(self) -> str:
        inv, r = self.inv, self.rng.random
        cols = ["desc", "qty", "unit", "rate", "amount"]
        if r() < 0.5:
            cols.insert(0, "pos")
        if r() < 0.3:
            cols.insert(cols.index("amount") + 1, "vat_amt")
            cols.append("gross")
        if r() < 0.3:
            cols.remove("rate")
        head = "".join(f"<th>{self.w(c)}</th>" for c in cols)
        rows = []
        for i, ln in enumerate(inv.lines, 1):
            vat = (ln.net * ln.rate / 100).quantize(Decimal("0.01"))
            cell = {"pos": str(i), "desc": html.escape(ln.description), "qty": str(ln.quantity),
                    "unit": html.escape(self.money(ln.unit_price)), "rate": f"{ln.rate:g}%",
                    "amount": html.escape(self.money(ln.net)), "vat_amt": html.escape(self.money(vat)),
                    "gross": html.escape(self.money(ln.net + vat))}  # fmt: skip
            rows.append(
                "<tr>"
                + "".join(f"<td{' class=n' if c != 'desc' else ''}>{cell[c]}</td>" for c in cols)
                + "</tr>"
            )
        return f"<table class=lines><tr>{head}</tr>{''.join(rows)}</table>"

    def totals_block(self) -> str:
        inv, r = self.inv, self.rng.random
        rows: list[tuple[str, str]] = []
        positive = sum((ln.net for ln in inv.lines if ln.net > 0), Decimal(0))
        if positive != inv.net:  # a discount line: the sum before it only looks like the net
            rows.append((self.label("lines_sum"), html.escape(self.money(positive))))
        elif r() < 0.25:  # the sum of the lines, the net by another name
            rows.append((self.label("lines_sum"), self.amount("NET", inv.net)))
        rows.append((self.label("net"), self.amount("NET", inv.net)))
        by_rate = inv.vat_by_rate()
        if len(by_rate) > 1 or r() < 0.3:
            for rate, (net, vat) in by_rate.items():
                rows.append(
                    (
                        f"{self.w('vat')} {rate:g}% ({html.escape(self.money(net))})",
                        html.escape(self.money(vat)),
                    )
                )
        rows.append((self.label("vat"), self.amount("VAT", inv.vat)))
        rows.append((self.label("total"), self.amount("TOTAL", inv.total)))
        if r() < 0.2:
            rows.append((self.label("paid"), html.escape(self.money(Decimal(0)))))
            rows.append((self.label("total"), self.amount("TOTAL", inv.total)))
        style = self.rng.choice((1, 5, 5, 3, 0))
        out = f"<div class=totals>{self.pairs(rows, style)}</div>"
        if r() < 0.25:  # a VAT summary table above the sums
            head = "".join(
                f"<th>{h}</th>"
                for h in (self.w("rate"), self.w("net"), self.w("vat_amt"), self.w("gross"))
            )
            body = "".join(
                f"<tr><td>{rate:g}%</td><td class=n>{html.escape(self.money(n))}</td>"
                f"<td class=n>{html.escape(self.money(v))}</td><td class=n>{html.escape(self.money(n + v))}</td></tr>"
                for rate, (n, v) in by_rate.items()
            )
            out = f"<table class=lines><tr>{head}</tr>{body}</table>" + out
        if self.inv.lang == "pl" and r() < 0.3:
            out += (
                f"<p>{self.label('words')} {money_words(inv.total)} {html.escape(inv.currency)}</p>"
            )
        return out

    def payment_block(self) -> str:
        inv, r = self.inv, self.rng.random
        parts: list[tuple[str, str]] = []
        if self.has_due and not getattr(self, "due_shown", False):
            if r() < 0.4:
                parts.append(("", self.pay_sentence() if self.has_iban else
                              f"{self.label('due')} {self.date('DUE_DATE', inv.due)}"))  # fmt: skip
                self.iban_shown = self.has_iban
            else:
                parts.append((self.label("due"), self.date("DUE_DATE", inv.due)))
        elif r() < 0.6:
            days = str((inv.due - inv.issued).days)
            parts.append(("", self.phrase("terms", d=days)))
        if r() < 0.25:
            parts.append(
                ("", self.phrase("early", p=str(self.rng.choice((2, 3))), date=self.d(self.early)))
            )
        if r() < 0.4:
            parts.append(("", self.phrase("method")))
        if self.has_iban and not getattr(self, "iban_shown", False):
            if r() < 0.4:
                parts.append((self.label("bank_name"), html.escape(self.bank_name)))
            parts.append((self.label("iban"), self.iban()))
            parts.append((self.label("bic"), html.escape(inv.bic)))
        head = f"<b>{self.w('bank')}</b><br>" if r() < 0.5 else ""
        body = "<br>".join(f"{k} {v}".strip() for k, v in parts)
        return f"<div class=pay>{head}{body}</div>"

    def footer(self) -> str:
        s, r = self.inv.seller, self.rng.random
        cols = [f"{self.f('SELLER', s.name)}<br>{'<br>'.join(map(html.escape, s.address))}"]
        ids = []
        if self.has_seller_vat:
            ids.append(f"{self.label('vat_id')} {self.vat_id('SELLER_VAT', s.vat)}")
        ids.append(f"{self.label('tax_no')} {html.escape(self.tax_no)}")
        cols.append("<br>".join(ids))
        if self.repeat_iban and self.has_iban:
            cols.append(
                f"{html.escape(self.bank_name)}<br>{self.label('iban')} {self.iban()}<br>{self.label('bic')} {html.escape(self.inv.bic)}"
            )
        if r() < 0.5:
            cols.append(
                f"{html.escape(s.phone)}<br>{html.escape(s.email)}<br>{html.escape(self.site)}"
            )
        return "<div class='row foot small'>" + "".join(f"<div>{c}</div>" for c in cols) + "</div>"

    def page_mark(self, a: int, b: int) -> str:
        return f"<p class='small right'>{self.phrase('page', a=str(a), b=str(b))}</p>"


def row(*cells: str) -> str:
    return "<div class=row>" + "".join(f"<div>{c}</div>" for c in cells if c) + "</div>"


def composed(c: Composer) -> str:  # noqa: PLR0912 (one random choice a block)
    rng, r, inv = c.rng, c.rng.random, c.inv
    title, number_shown, date_shown = c.title_line()
    title_html = f"<h1>{title}</h1>"
    meta = c.meta_block(number_shown, date_shown)
    wide_meta = c.last_style == 3  # a header-row table needs the page's width
    seller_head = r() < 0.5
    # the headings in a row of their own above the two blocks ("To  From"), apart from the names
    detached = not seller_head and r() < 0.3
    seller = c.letterhead() if seller_head else c.party_block(inv.seller, "seller", not detached)
    buyer = c.party_block(inv.buyer, "buyer", not detached)
    top = rng.choice(("a", "b", "c", "d"))
    if seller_head:
        head = (
            row(seller, title_html + meta)
            if top in "ab" and not wide_meta
            else seller + (title_html + meta if wide_meta else row(title_html, meta))
        )
        parties = row(buyer, c.ship_block() if r() < 0.25 else "")
    else:
        head = row(title_html, meta) if top in "ac" and not wide_meta else title_html + meta
        order = ["seller", "buyer"] if r() < 0.6 else ["buyer", "seller"]
        blocks = {"seller": seller, "buyer": buyer}
        if detached:
            labels = [f"<b>{c.label(k)}</b>" for k in order]
            parties = row(*labels) + row(*(blocks[k] for k in order))
        else:
            parties = (
                row(*(blocks[k] for k in order)) if r() < 0.7 else "".join(blocks[k] for k in order)
            )
        if r() < 0.2:
            parties += c.ship_block()
        if r() < 0.2:  # the seller's name again at the top, over its own block below
            head = f"<div class=big>{c.f('SELLER', inv.seller.name)}</div>" + head
    if r() < 0.15:  # lines of the software that made the PDF: dates and codes that are no field
        head = c.software_lines() + head
    if r() < 0.25:
        head, parties = parties, head  # the parties before the title
    body = [head, parties]
    if r() < 0.15:
        body.append(f"<p class=small>{c.phrase('reverse')}</p>")
    body.append(c.lines_table())
    pages = 1
    if r() < 0.2:  # a page mark and the header repeated mid-way, as a second page reads
        body.append(c.page_mark(1, 2))
        again = f"{c.w('title')} {c.f('NUMBER', inv.number)}" if r() < 0.6 else ""
        body.append(f"<p class=small>{again}</p>")
        pages = 2
    totals, pay = c.totals_block(), c.payment_block()
    body.append(row(pay, totals) if r() < 0.3 else totals + pay)
    if r() < 0.3:
        body.append(f"<p class=small>{c.label('contact')} {html.escape(c.person)}</p>")
    if c.repeat_seller:
        body.append(c.footer())
    if pages == 2 or r() < 0.2:
        body.append(c.page_mark(pages, pages))
    return "".join(body)


CSS = """
@page {{ size: A4; margin: 16mm 14mm; }}
body {{ font-family: {font}; font-size: {size}px; color: #111; line-height: {lh}; }}
h1 {{ font-size: {h1}px; margin: 0 0 8px; text-align: {talign}; }}
.row {{ display: flex; justify-content: space-between; gap: {gap}px; margin-bottom: 14px; }}
.row > div {{ flex: 1; }} .right {{ text-align: right; }}
.box {{ border: 1px solid #888; padding: 8px; }} .lab {{ font-size: .85em; color: #555; }}
.flow {{ display: flex; flex-wrap: wrap; gap: 6px 18px; }} .stack {{ min-width: 90px; }}
table {{ border-collapse: collapse; }} .lines {{ width: 100%; margin: 12px 0; }}
.lines th, .lines td {{ border-bottom: 1px solid #ccc; padding: 3px 5px; text-align: left; }}
.hdr {{ margin: 4px 0; }} .hdr th, .hdr td {{ border: 1px solid #bbb; padding: 3px 8px; text-align: left; }}
.kv td {{ padding: 2px 10px 2px 0; vertical-align: top; }} .n {{ text-align: right; }}
.totals {{ margin: 8px 0 8px auto; max-width: {tw}%; }} .pay {{ margin: 10px 0; }}
.big {{ font-size: 1.7em; font-weight: bold; }} .small {{ font-size: .82em; color: #444; }}
.head {{ margin-bottom: 14px; }} .foot {{ border-top: 1px solid #999; padding-top: 6px; margin-top: 20px; }}
.party {{ margin-bottom: 8px; }}
"""


def render_composed(inv: Invoice, rng: random.Random) -> str:
    if rng.random() < 0.15:  # a discount line, in the rate of the first line
        first = inv.lines[0]
        cut = -(inv.net * Decimal(rng.choice((3, 5, 10))) / 100).quantize(Decimal("0.01"))
        words = EXTRA[inv.lang]["discount"]
        inv = dataclasses.replace(
            inv, lines=(*inv.lines, Line(rng.choice(words), 1, cut, first.rate))
        )
    c = Composer(inv, rng)
    css = CSS.format(
        font=rng.choice(FONTS), size=rng.choice((10, 11, 12, 13)), lh=rng.choice((1.25, 1.35, 1.5)),
        h1=rng.choice((16, 20, 24, 30)), talign=rng.choice(("left", "left", "right", "center")),
        gap=rng.choice((16, 24, 40)), tw=rng.choice((45, 55, 100)),
    )  # fmt: skip
    body = composed(c)
    return f'<!doctype html><html lang="{inv.lang}"><meta charset="utf-8"><style>{css}</style><body>{body}</body></html>'
