# ADR 004 — Next.js + Leaflet pour le frontend cartographique

**Date** : 2026-08
**Statut** : Accepté

## Contexte

Il faut une carte interactive de France avec des centaines de marqueurs, un fil d'événements paginé, et un mode hors ligne (PWA).

## Décision

**Next.js 16** (App Router, export statique pour l'APK) + **Leaflet** avec `react-leaflet` et `react-leaflet-cluster` pour les marqueurs.

## Conséquences

- **Positives** : SSR/SSG, PWA via service worker, carte performante avec clustering, export statique embarqué dans l'APK Capacitor.
- **Négatives** : Leaflet nécessite `dynamic import` avec `ssr: false`. Le service worker doit être neutre pendant les tests Playwright.
- **Leçon** : `/events/map` sert les marqueurs allégés, la fiche complète est chargée au clic (évite de charger les résumés de centaines de marqueurs).
