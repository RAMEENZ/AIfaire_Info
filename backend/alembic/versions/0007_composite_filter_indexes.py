"""Index composites pour les filtres fréquents de /events.

Les requêtes de /events filtrent presque toujours par catégorie ET par plage
de dates, ou par département (lieu_code_insee) ET par date. Les index
unitaires existants (categorie, date_publication) obligent Postgres à choisir
l'un des deux puis à filtrer l'autre en parcours — sur une table de dizaines
de milliers de lignes, un index composite (categorie, date_publication DESC)
est nettement plus efficace.

Index ajoutés :
- ix_events_categorie_date : (categorie, date_publication DESC)
- ix_events_dept_date      : (lieu_code_insee, date_publication DESC)
- ix_events_source_date    : (source, date_publication DESC) — complète
  ix_events_source_gravite pour les requêtes par source seule.

Revision ID: 0007_composite_filter_indexes
Revises: 0006_drop_duplicate_geom_index
Create Date: 2026-12-09

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007_composite_filter_indexes"
down_revision: Union[str, None] = "0006_drop_duplicate_geom_index"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_events_categorie_date "
        "ON events (categorie, date_publication DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_events_dept_date "
        "ON events (lieu_code_insee, date_publication DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_events_source_date "
        "ON events (source, date_publication DESC)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_events_categorie_date")
    op.execute("DROP INDEX IF EXISTS ix_events_dept_date")
    op.execute("DROP INDEX IF EXISTS ix_events_source_date")
