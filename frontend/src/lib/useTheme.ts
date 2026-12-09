"use client";

import { useCallback, useEffect, useState } from "react";

import { ecrireStockage, lireStockage } from "./stockage";

/**
 * Thème clair/sombre : préférence mémorisée (localStorage), à défaut celle du
 * système. La classe `dark` est posée avant le premier rendu par le script de
 * layout.tsx ; ce hook ne fait que resynchroniser l'état React au montage et
 * basculer à la demande.
 */
export function useTheme() {
  const [darkMode, setDarkMode] = useState(false);

  useEffect(() => {
    const stored = lireStockage("theme");
    const isDark =
      stored === "dark" ||
      (!stored && window.matchMedia("(prefers-color-scheme: dark)").matches);
    setDarkMode(isDark);
  }, []);

  const toggleDark = useCallback(() => {
    setDarkMode((prev) => {
      const next = !prev;
      if (next) {
        document.documentElement.classList.add("dark");
        ecrireStockage("theme", "dark");
      } else {
        document.documentElement.classList.remove("dark");
        ecrireStockage("theme", "light");
      }
      return next;
    });
  }, []);

  return { darkMode, toggleDark };
}
