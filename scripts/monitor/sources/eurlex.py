from lxml import html

from ..model import Evidence


def check(batch, client, case, celex):
    url = f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"
    root = html.fromstring(client.get("eurlex", url, "text/html"))
    # A request URL, echoed in navigation, is insufficient to verify identity.
    titles = root.xpath('//*[@id="title" or @id="title-en"]')
    if not titles or case.split("(")[0] not in root.text_content():
        raise ValueError("No identifiable EUR-Lex notice and matching procedure in the HTML")
    ev = Evidence("eurlex", url, celex, "Title and procedure in EUR-Lex notice")
    batch.add("case", case, ev, eurlex_title=titles[0].text_content().strip(), celex=celex)
    batch.check("eurlex", url, "parsed", celex=celex)
