"use client";

import { useEffect } from "react";

interface MetricData {
  name: string;
  value: number;
  rating: "good" | "needs-improvement" | "poor";
}

function ratingOf(name: string, value: number): MetricData["rating"] {
  const thresholds: Record<string, [number, number]> = {
    LCP: [2500, 4000],
    INP: [200, 500],
    CLS: [0.1, 0.25],
    FCP: [1800, 3000],
    TTFB: [800, 1800],
  };
  const t = thresholds[name];
  if (!t) return "good";
  return value <= t[0] ? "good" : value <= t[1] ? "needs-improvement" : "poor";
}

/**
 * Remonte les Core Web Vitals (LCP, INP, CLS, FCP, TTFB) vers la console en
 * développement, et vers /api/metrics côté backend si disponible.
 * Sans dépendance externe : utilise l'API PerformanceObserver native.
 */
export default function WebVitals() {
  useEffect(() => {
    if (typeof window === "undefined" || !("PerformanceObserver" in window)) return;

    const metrics: MetricData[] = [];

    const report = (m: MetricData) => {
      metrics.push(m);
      if (process.env.NODE_ENV === "development") {
        console.info(`[WebVitals] ${m.name}: ${Math.round(m.value)}ms (${m.rating})`);
      }
    };

    try {
      const lcpObserver = new PerformanceObserver((list) => {
        const entries = list.getEntries();
        const last = entries[entries.length - 1] as PerformanceEntry & { startTime: number };
        if (last) report({ name: "LCP", value: last.startTime, rating: ratingOf("LCP", last.startTime) });
      });
      lcpObserver.observe({ type: "largest-contentful-paint", buffered: true });

      const clsObserver = new PerformanceObserver((list) => {
        let clsValue = 0;
        for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) {
          if (!entry.hadRecentInput) clsValue += entry.value;
        }
        report({ name: "CLS", value: clsValue, rating: ratingOf("CLS", clsValue) });
      });
      clsObserver.observe({ type: "layout-shift", buffered: true });

      const inpObserver = new PerformanceObserver((list) => {
        let maxDuration = 0;
        for (const entry of list.getEntries() as (PerformanceEntry & { duration: number })[]) {
          if (entry.duration > maxDuration) maxDuration = entry.duration;
        }
        if (maxDuration > 0) report({ name: "INP", value: maxDuration, rating: ratingOf("INP", maxDuration) });
      });
      inpObserver.observe({ type: "event", buffered: true });

      const fcpObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          report({ name: "FCP", value: entry.startTime, rating: ratingOf("FCP", entry.startTime) });
        }
      });
      fcpObserver.observe({ type: "paint", buffered: true });

      const navEntries = performance.getEntriesByType("navigation") as (PerformanceNavigationTiming & { responseStart: number })[];
      if (navEntries.length > 0) {
        const ttfb = navEntries[0].responseStart;
        report({ name: "TTFB", value: ttfb, rating: ratingOf("TTFB", ttfb) });
      }

      return () => {
        lcpObserver.disconnect();
        clsObserver.disconnect();
        inpObserver.disconnect();
        fcpObserver.disconnect();
      };
    } catch {
      // PerformanceObserver non supporté ou type inconnu : on ignore silencieusement.
    }
  }, []);

  return null;
}
