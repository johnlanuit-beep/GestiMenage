/* Palette de couleurs : trios intégrés et palette personnalisée (3 couleurs choisies par l’utilisateur).
   Les tokens `--l-…` / `--lrgb-…` (thème clair) et `--d-…` / `--drgb-…` (thème sombre) sont lus
   dans la feuille de style déjà chargée, puis recalculés par décalage de teinte pour la palette
   personnalisée. Aucune couleur n’est dupliquée ici : changer app.css suffit. */
(function () {
  'use strict';

  const ALLOWED = ['emeraude', 'rose', 'lavande', 'ambre', 'ocean', 'custom'];
  const DEFAULT_COLORS = { accent: '#14856b', soft: '#e9f5ef', ink: '#18332e' };
  // Références de la palette d’origine (Émeraude) : la palette personnalisée s’ancre dessus.
  const REFERENCE = {
    accent: { saturation: 0.739, lightness: 0.300 },
    soft: { saturation: 0.375 },
    ink: { saturation: 0.360, lightness: 0.147 },
  };
  const STORAGE_PALETTE = 'gestimenage-palette';
  const STORAGE_COLORS = 'gestimenage-palette-colors';
  const STYLE_ID = 'customPaletteStyle';

  let tokenMaps = null;

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function hexToRgb(hex) {
    let value = String(hex || '').replace('#', '');
    if (value.length === 3) value = value.split('').map(c => c + c).join('');
    return [parseInt(value.slice(0, 2), 16), parseInt(value.slice(2, 4), 16), parseInt(value.slice(4, 6), 16)];
  }

  function rgbToHex(r, g, b) {
    return '#' + [r, g, b].map(v => clamp(Math.round(v), 0, 255).toString(16).padStart(2, '0')).join('');
  }

  function rgbToHsl(r, g, b) {
    const rn = r / 255;
    const gn = g / 255;
    const bn = b / 255;
    const max = Math.max(rn, gn, bn);
    const min = Math.min(rn, gn, bn);
    const l = (max + min) / 2;
    let h = 0;
    let s = 0;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      if (max === rn) h = ((gn - bn) / d + (gn < bn ? 6 : 0)) / 6;
      else if (max === gn) h = ((bn - rn) / d + 2) / 6;
      else h = ((rn - gn) / d + 4) / 6;
    }
    return [h, s, l];
  }

  function hslToRgb(h, s, l) {
    const hue = ((h % 1) + 1) % 1;
    if (s === 0) return [l * 255, l * 255, l * 255];
    const hue2rgb = (p, q, t) => {
      let tt = t;
      if (tt < 0) tt += 1;
      if (tt > 1) tt -= 1;
      if (tt < 1 / 6) return p + (q - p) * 6 * tt;
      if (tt < 1 / 2) return q;
      if (tt < 2 / 3) return p + (q - p) * (2 / 3 - tt) * 6;
      return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    return [hue2rgb(p, q, hue + 1 / 3) * 255, hue2rgb(p, q, hue) * 255, hue2rgb(p, q, hue - 1 / 3) * 255];
  }

  function toHex(value, fallback) {
    const raw = String(value || '').trim();
    if (/^#[0-9a-fA-F]{6}$/.test(raw)) return raw.toLowerCase();
    if (/^#[0-9a-fA-F]{3}$/.test(raw)) return ('#' + raw.slice(1).split('').map(c => c + c).join('')).toLowerCase();
    const rgb = raw.match(/^rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})/i);
    if (rgb) return rgbToHex(Number(rgb[1]), Number(rgb[2]), Number(rgb[3]));
    return fallback;
  }

  function normalizeColors(raw, fallback) {
    const base = fallback || DEFAULT_COLORS;
    const source = raw && typeof raw === 'object' ? raw : {};
    const safeBase = {
      accent: toHex(base.accent, DEFAULT_COLORS.accent),
      soft: toHex(base.soft, DEFAULT_COLORS.soft),
      ink: toHex(base.ink, DEFAULT_COLORS.ink),
    };
    return {
      accent: toHex(source.accent, safeBase.accent),
      soft: toHex(source.soft, safeBase.soft),
      ink: toHex(source.ink, safeBase.ink),
    };
  }

  function readTokens() {
    if (tokenMaps) return tokenMaps;
    const light = { hex: {}, rgb: {} };
    const dark = { hex: {}, rgb: {} };
    const collect = (style, target, prefix) => {
      for (let i = 0; i < style.length; i += 1) {
        const name = style[i];
        if (!name.startsWith('--' + prefix + '-') && !name.startsWith('--' + prefix + 'rgb-')) continue;
        const value = String(style.getPropertyValue(name) || '').trim();
        if (name.startsWith('--' + prefix + 'rgb-')) {
          if (/^\d+\s+\d+\s+\d+$/.test(value)) target.rgb[name] = value;
        } else if (/^#[0-9a-fA-F]{6}$/.test(value)) {
          target.hex[name] = value.toLowerCase();
        }
      }
    };
    for (const sheet of Array.from(document.styleSheets || [])) {
      if (!sheet.href) continue; // ignore les styles injectés dynamiquement
      let rules;
      try { rules = sheet.cssRules; } catch (error) { continue; }
      for (const rule of Array.from(rules || [])) {
        if (!rule.selectorText || !rule.style) continue;
        if (rule.selectorText === ':root') collect(rule.style, light, 'l');
        else if (rule.selectorText === 'html[data-theme="dark"]') collect(rule.style, dark, 'd');
      }
    }
    tokenMaps = { light, dark };
    return tokenMaps;
  }

  function transformColor(hex, colors) {
    const [r, g, b] = hexToRgb(hex);
    const [h, s, l] = rgbToHsl(r, g, b);
    const accent = rgbToHsl(...hexToRgb(colors.accent));
    const soft = rgbToHsl(...hexToRgb(colors.soft));
    const ink = rgbToHsl(...hexToRgb(colors.ink));
    let target;
    if (l < 0.22) {
      // Surfaces foncées (barre latérale, fonds du thème sombre, encres foncées)
      target = [
        ink[0],
        clamp(s * (ink[1] / REFERENCE.ink.saturation), 0, 1),
        clamp(l * (ink[2] / REFERENCE.ink.lightness), 0.02, 0.42),
      ];
    } else if (l > 0.80) {
      // Teintes pâles (fonds des encarts, bordures douces, texte du thème sombre)
      target = [soft[0], clamp(s * (soft[1] / REFERENCE.soft.saturation), 0, 1), l];
    } else {
      // Accent principal (boutons, liens, sélections) et ses nuances
      const anchorL = Math.min(accent[2], 0.55);
      target = [
        accent[0],
        clamp(accent[1] + (s - REFERENCE.accent.saturation), 0, 1),
        clamp(anchorL + (l - REFERENCE.accent.lightness), 0.08, 0.90),
      ];
    }
    const [nr, ng, nb] = hslToRgb(target[0], target[1], target[2]);
    return rgbToHex(nr, ng, nb);
  }

  function buildStyleText(colors) {
    const maps = readTokens();
    const blockFor = (target, selector) => {
      const lines = [];
      for (const [name, value] of Object.entries(target.hex)) {
        lines.push(`${name}:${transformColor(value, colors)}`);
      }
      for (const [name, value] of Object.entries(target.rgb)) {
        const parts = value.split(/\s+/).map(Number);
        if (parts.length < 3 || parts.some(Number.isNaN)) continue;
        const transformed = transformColor(rgbToHex(parts[0], parts[1], parts[2]), colors);
        const [rr, gg, bb] = hexToRgb(transformed);
        lines.push(`${name}:${rr} ${gg} ${bb}`);
      }
      return lines.length ? `${selector}{${lines.join(';')}}` : '';
    };
    return [blockFor(maps.light, ':root'), blockFor(maps.dark, 'html[data-theme="dark"]')]
      .filter(Boolean)
      .join('\n');
  }

  function removeCustomStyle() {
    const existing = document.getElementById(STYLE_ID);
    if (existing) existing.remove();
  }

  function apply(palette, colors, persistLocal) {
    const normalizedPalette = ALLOWED.includes(palette) ? palette : 'emeraude';
    const normalizedColors = normalizeColors(colors, DEFAULT_COLORS);
    document.documentElement.dataset.palette = normalizedPalette;
    if (normalizedPalette === 'custom') {
      let styleElement = document.getElementById(STYLE_ID);
      if (!styleElement) {
        styleElement = document.createElement('style');
        styleElement.id = STYLE_ID;
        document.head.appendChild(styleElement);
      }
      styleElement.textContent = buildStyleText(normalizedColors);
    } else {
      removeCustomStyle();
    }
    if (persistLocal) {
      try {
        localStorage.setItem(STORAGE_PALETTE, normalizedPalette);
        localStorage.setItem(STORAGE_COLORS, JSON.stringify(normalizedColors));
      } catch (error) { /* stockage indisponible */ }
    }
    return normalizedColors;
  }

  function bootstrap() {
    let palette = 'emeraude';
    let colors = { ...DEFAULT_COLORS };
    try {
      palette = localStorage.getItem(STORAGE_PALETTE) || 'emeraude';
      const raw = localStorage.getItem(STORAGE_COLORS);
      if (raw) colors = normalizeColors(JSON.parse(raw), DEFAULT_COLORS);
    } catch (error) { /* stockage indisponible */ }
    apply(palette, colors, false);
  }

  bootstrap();

  window.GestiPalette = {
    ALLOWED: ALLOWED.slice(),
    DEFAULT_COLORS: { ...DEFAULT_COLORS },
    apply: apply,
    normalizeColors: normalizeColors,
    transformColor: transformColor,
    toHex: toHex,
  };
})();
