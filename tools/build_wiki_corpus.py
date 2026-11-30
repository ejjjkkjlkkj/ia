"""Construit un corpus UTF-8 à partir d'un dump Wikipédia (CC BY-SA 4.0), lu en flux.

Le dump est décompressé à la volée et l'on s'arrête dès que la taille demandée est atteinte.
Les métadonnées (source, licence, date, transformations, empreinte) sont écrites à côté du corpus.

Usage :
  python tools/build_wiki_corpus.py --url <dump.xml.bz2> --max-mb 10 --sortie corpus/
"""
from __future__ import annotations

import argparse
import bz2
import hashlib
import json
import re
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://www.mediawiki.org/xml/schema/export-0.11/}"
MODELE_BALISE = re.compile(r"\{\{[^{}]*\}\}")
LIEN_WIKI = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
BALISE_HTML = re.compile(r"<[^>]+>")
BLANCS = re.compile(r"[ \t]+")


def nettoyer(texte: str) -> str:
    """Retire un balisage wiki simple : modèles, liens, balises HTML. Sans prétention d'exhaustivité."""
    for _ in range(3):
        texte = MODELE_BALISE.sub("", texte)
    texte = LIEN_WIKI.sub(r"\1", texte)
    texte = BALISE_HTML.sub("", texte)
    texte = texte.replace("'''", "").replace("''", "")
    texte = BLANCS.sub(" ", texte)
    lignes = [ligne.strip() for ligne in texte.splitlines()]
    return "\n".join(ligne for ligne in lignes if ligne)


def flux(url: str):
    requete = urllib.request.Request(url, headers={"User-Agent": "ia-corpus-builder/1.0"})
    reponse = urllib.request.urlopen(requete, timeout=120)
    return bz2.BZ2File(reponse)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--max-mb", type=float, default=10.0)
    p.add_argument("--sortie", type=Path, default=Path("corpus"))
    a = p.parse_args()

    limite = int(a.max_mb * 1_000_000)
    a.sortie.mkdir(parents=True, exist_ok=True)
    chemin = a.sortie / "corpus.txt"
    ecrit = 0
    pages = 0
    with chemin.open("w", encoding="utf-8") as sortie:
        for _, element in ET.iterparse(flux(a.url), events=("end",)):
            if element.tag != NS + "page":
                continue
            ns = element.findtext(NS + "ns")
            redirection = element.find(NS + "redirect") is not None
            texte_brut = element.findtext(f"{NS}revision/{NS}text") or ""
            element.clear()
            if ns != "0" or redirection or not texte_brut:
                continue
            bloc = nettoyer(texte_brut) + "\n\n"
            octets = bloc.encode("utf-8")
            if ecrit + len(octets) > limite:
                octets = octets[: max(0, limite - ecrit)].decode("utf-8", errors="ignore").encode("utf-8")
                sortie.write(octets.decode("utf-8"))
                ecrit += len(octets)
                break
            sortie.write(bloc)
            ecrit += len(octets)
            pages += 1

    empreinte = hashlib.sha256(chemin.read_bytes()).hexdigest()
    meta = {
        "source": a.url,
        "licence": "CC BY-SA 4.0 (Wikipédia)",
        "transformations": ["espaces-normalisés", "modeles-retires", "liens-simplifies", "html-retire", "redirections-exclues"],
        "pages": pages,
        "octets": ecrit,
        "corpus_sha256": empreinte,
    }
    (a.sortie / "corpus.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
