"""Date d'une entrée RSS/Atom, toujours en UTC.

Trois connecteurs (presse, incendies, Bison Futé) en avaient chacun une copie.
Le repli sur ``parsedate_to_datetime`` y gardait le décalage d'origine
(« +02:00 ») : la chaîne ISO produite ne se triait plus avec les autres, alors
que la sélection presse trie les articles par ``date_publication`` en
comparant des chaînes, en les supposant toutes en UTC.
"""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any


def entry_datetime(entry: Any) -> datetime:
    """Date de publication (à défaut de mise à jour) d'une entrée feedparser.

    Les champs ``*_parsed`` sont déjà ramenés en UTC par feedparser. Le repli
    sur la chaîne brute est converti en UTC ; une chaîne sans fuseau est
    supposée en UTC. Sans date exploitable : maintenant.
    """
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, None)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
            except Exception:
                continue
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    return datetime.now(timezone.utc)
