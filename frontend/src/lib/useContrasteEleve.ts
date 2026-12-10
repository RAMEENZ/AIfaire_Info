"use client";

import { useCallback, useEffect, useState } from "react";

import { ecrireStockage, lireStockage } from "./stockage";

/**
 * Mode contraste élevé : préférence mémorisée (localStorage), à défaut celle
 * du système (`prefers-contrast: more`). Ajoute la classe `contrast-high` sur
 * <html> pour activer les règles CSS dédiées dans globals.css.
 */
export function useContrasteEleve() {
  const [contrastHigh, setContrastHigh] = useState(false);

  useEffect(() => {
    const stored = lireStockage("contrast-high");
    const isHigh =
      stored === "1" ||
      (!stored && window.matchMedia("(prefers-contrast: more)").matches);
    setContrastHigh(isHigh);
    if (isHigh) document.documentElement.classList.add("contrast-high");
  }, []);

  const toggleContrast = useCallback(() => {
    setContrastHigh((prev) => {
      const next = !prev;
      if (next) {
        document.documentElement.classList.add("contrast-high");
        ecrireStockage("contrast-high", "1");
      } else {
        document.documentElement.classList.remove("contrast-high");
        ecrireStockage("contrast-high", "0");
      }
      return next;
    });
  }, []);

  return { contrastHigh, toggleContrast };
}
