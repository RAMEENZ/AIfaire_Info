# ADR 001 — PostGIS pour la géolocalisation

**Date** : 2026-07
**Statut** : Accepté

## Contexte

Le projet géolocalise des événements sur une carte de France. Il faut stocker des coordonnées (lat/lon), les interroger par zone (bbox, département) et les servir rapidement à l'API.

## Décision

Utiliser **PostgreSQL 16 + PostGIS 3.4** avec une colonne `Geometry(POINT, SRID=4326)` et un index GiST.

## Conséquences

- **Positives** : requêtes spatiales natives (`ST_Contains`, `ST_DWithin`), index GiST performant, GeoAlchemy2 pour l'ORM, données GeoJSON servies directement.
- **Négatives** : dépendance à l'extension PostGIS (résolue par l'image Docker `postgis/postgis:16-3.4`).
- **Risques atténués** : un seul index GiST sur `geom` (le doublon de GeoAlchemy2 a été supprimé en migration 0006).
