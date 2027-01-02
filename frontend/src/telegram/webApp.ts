// Minimal typed bridge to the Telegram WebApp JS SDK loaded via the
// <script> tag in index.html. ERA AURA×ORBIT uses a dark blue glass chrome
// aligned with Telegram Mini App header/background/bottom bar.
interface TelegramHapticFeedback {
  impactOccurred?: (style: "light" | "medium" | "heavy" | "rigid" | "soft") => void;
  notificationOccurred?: (type: "error" | "success" | "warning") => void;
  selectionChanged?: () => void;
}

interface TelegramBackButton {
  isVisible?: boolean;
  show?: () => void;
  hide?: () => void;
  onClick?: (callback: () => void) => void;
  offClick?: (callback: () => void) => void;
}

interface TelegramWebApp {
  initData: string;
  ready: () => void;
  expand: () => void;
  colorScheme: "light" | "dark";
  themeParams: Record<string, string | undefined>;
  onEvent: (eventType: string, callback: () => void) => void;
  offEvent?: (eventType: string, callback: () => void) => void;
  isActive?: boolean;
  isExpanded?: boolean;
  viewportStableHeight?: number;
  safeAreaInset?: { top: number; bottom: number; left: number; right: number };
  contentSafeAreaInset?: { top: number; bottom: number; left: number; right: number };
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  setBottomBarColor?: (color: string) => void;
  openTelegramLink?: (url: string) => void;
  openLink?: (url: string) => void;
  close?: () => void;
  shareMessage?: (msgId: string, callback?: (success: boolean) => void) => void;
  BackButton?: TelegramBackButton;
  HapticFeedback?: TelegramHapticFeedback;
  isVerticalSwipesEnabled?: boolean;
  disableVerticalSwipes?: () => void;
  enableVerticalSwipes?: () => void;
  addToHomeScreen?: () => void;
  checkHomeScreenStatus?: (callback: (status: string) => void) => void;
}

interface TelegramNamespace {
  WebApp?: TelegramWebApp;
}

declare global {
  interface Window {
    Telegram?: TelegramNamespace;
  }
}

export function getTelegramWebApp(): TelegramWebApp | null {
  return window.Telegram?.WebApp ?? null;
}

/** Telegram for Android reports its own performance class in the User-Agent:
 * `Telegram-Android/11.3.3 (Motorola moto g(7); Android 10; SDK 29; LOW)`. */
export function isLowEndAndroid(userAgent: string = navigator.userAgent): boolean {
  return /Telegram-Android\/.*;\s*LOW\)/i.test(userAgent);
}

export function getInitData(): string {
  return getTelegramWebApp()?.initData ?? "";
}

export function initTelegramWebApp(): void {
  const webApp = getTelegramWebApp();
  applyTelegramTheme();
  webApp?.ready();
  webApp?.expand();
  // Re-apply ERA chrome if Telegram itself changes theme while the Mini App is open.
  webApp?.onEvent("themeChanged", applyTelegramTheme);
  syncTelegramSafeArea();
  if (webApp && !safeAreaBound) {
    safeAreaBound = true;
    for (const event of ["safeAreaChanged", "contentSafeAreaChanged", "viewportChanged"]) {
      webApp.onEvent(event, syncTelegramSafeArea);
    }
  }
  bindPrimaryButtonHaptics();
}

let safeAreaBound = false;
function syncTelegramSafeArea(): void {
  const app = getTelegramWebApp();
  for (const side of ["top", "bottom", "left", "right"] as const) {
    const value = Math.max(0, app?.safeAreaInset?.[side] ?? 0, app?.contentSafeAreaInset?.[side] ?? 0);
    document.documentElement.style.setProperty("--era-tg-" + side, Number.isFinite(value) ? value + "px" : "0px");
  }
  document.documentElement.style.setProperty("--era-tg-hidden-bottom", `${telegramHiddenBottom(app)}px`);
}

/**
 * Telegram may show only the top part of a collapsed Mini App while the
 * WebView keeps its full height, leaving the page bottom below the screen.
 * Only a collapsed app reports that gap; expanded and fullscreen apps get 0.
 */
export function telegramHiddenBottom(
  app: Pick<TelegramWebApp, "isExpanded" | "viewportStableHeight"> | null,
  windowHeight: number = window.innerHeight,
): number {
  if (!app || app.isExpanded !== false) return 0;
  const stable = app.viewportStableHeight;
  if (typeof stable !== "number" || !Number.isFinite(stable) || stable <= 0) return 0;
  const hidden = Math.round(windowHeight - stable);
  if (hidden < 8) return 0;
  return Math.min(hidden, Math.round(windowHeight * 0.5));
}

export function getColorScheme(): "light" | "dark" {
  return "dark";
}

const AURA_BG = "#0b0a2e";
const AURA_BAR = "#0e173c";

export function applyTelegramTheme(): void {
  document.documentElement.dataset.theme = "aura";
  document.documentElement.style.backgroundColor = AURA_BG;
  document.body?.style.setProperty("background-color", AURA_BG);

  const webApp = getTelegramWebApp();
  // Keep Telegram's surrounding Mini App chrome visually continuous with AURA.
  try { webApp?.setHeaderColor?.(AURA_BG); } catch { /* older clients */ }
  try { webApp?.setBackgroundColor?.(AURA_BG); } catch { /* older clients */ }
  try { webApp?.setBottomBarColor?.(AURA_BAR); } catch { /* older clients */ }
}

function currentHashRoute(): string {
  return window.location.hash.replace(/^#\/?/, "").replace(/^\//, "").replace(/\/$/, "");
}

function parentRoute(route: string): string | null {
  const roots = new Set([
    "",
    "home",
    "projects",
    "participation",
    "opportunities",
    "profile",
    "admin",
    "leader",
    "community",
    "discover",
  ]);
  if (roots.has(route)) return null;
  if (["people", "teams", "ideas"].includes(route)) return "home";
  if (route === "literature") return "discover/leisure";
  if (/^literature\/\d+$/.test(route)) return "literature";
  if (route === "games") return "discover/leisure";
  if (route.startsWith("discover/")) return "discover";

  if (route === "development" || route === "progress") return "home";
  if (route.startsWith("development/")) return "development";
  if (route === "era-pro") return "opportunities";

  if (/^admin\/events\/\d+$/.test(route) || /^admin\/projects\/\d+$/.test(route)) return "admin";
  if (route.startsWith("admin/")) return "admin";

  if (/^projects\/\d+$/.test(route)) return "projects";
  if (/^events\/\d+$/.test(route) || route === "events") return "participation";
  if (/^tasks\/\d+$/.test(route)) return "tasks";
  if (route === "tasks" || route === "calendar" || route === "history") return "home";

  if (/^users\/\d+$/.test(route)) return "people";
  if (/^(opportunities|auctions|rewards|surveys|media)\/\d+$/.test(route)) return "opportunities";
  if (["auctions", "rewards", "surveys", "media", "leaderboard"].includes(route)) return "opportunities";
  if (["media/guide", "media/era", "media/ksoors"].includes(route)) return "media";

  if (route.startsWith("leader/")) return "leader";
  return "home";
}

/**
 * Keep Telegram's native BackButton deterministic for every hash-routed child screen.
 * We intentionally do not depend on WebView browser history: Telegram can inject its
 * own entries, which made the arrow appear only sometimes on iOS/Android.
 */
export function initTelegramBackNavigation(): () => void {
  const backButton = getTelegramWebApp()?.BackButton;
  if (!backButton?.show || !backButton.hide || !backButton.onClick) return () => {};

  const sync = () => {
    const parent = parentRoute(currentHashRoute());
    try {
      if (parent) backButton.show?.();
      else backButton.hide?.();
    } catch {
      // Older Telegram clients may expose a partial BackButton implementation.
    }
  };

  const goBack = () => {
    const parent = parentRoute(currentHashRoute());
    if (!parent) {
      sync();
      return;
    }
    window.location.hash = `#/${parent}`;
  };

  backButton.onClick(goBack);
  window.addEventListener("hashchange", sync);
  sync();

  return () => {
    window.removeEventListener("hashchange", sync);
    try { backButton.offClick?.(goBack); } catch { /* unsupported client */ }
    try { backButton.hide?.(); } catch { /* unsupported client */ }
  };
}

export function openTelegramShare(url: string, text: string): boolean {
  const webApp = getTelegramWebApp();
  if (!webApp?.openTelegramLink) return false;
  const shareUrl = new URL("https://t.me/share/url");
  shareUrl.searchParams.set("url", url);
  shareUrl.searchParams.set("text", text);
  try {
    webApp.openTelegramLink(shareUrl.toString());
    return true;
  } catch {
    return false;
  }
}

let swipeLocks = 0;
let restoreSwipes = false;

/** Stop swipe-to-minimise while a draggable sheet is open. Returns the release. */
export function lockTelegramVerticalSwipes(): () => void {
  const webApp = getTelegramWebApp();
  if (swipeLocks++ === 0) {
    restoreSwipes = webApp?.isVerticalSwipesEnabled === true;
    try { if (restoreSwipes) webApp?.disableVerticalSwipes?.(); } catch { /* unsupported client */ }
  }
  return () => {
    if (--swipeLocks > 0 || !restoreSwipes) return;
    try { webApp?.enableVerticalSwipes?.(); } catch { /* unsupported client */ }
  };
}

/**
 * Reports whether Telegram can put an ERA icon on the phone's home screen
 * (Bot API 8.0+). Old clients and ones that say "unsupported" never report
 * true; an icon that already exists reports false. Returns the unsubscribe.
 */
export function watchHomeScreenOffer(onChange: (canAdd: boolean) => void, onAdded: () => void): () => void {
  const webApp = getTelegramWebApp();
  if (!webApp?.addToHomeScreen || !webApp.checkHomeScreenStatus) return () => {};
  let active = true;
  const added = () => { onChange(false); onAdded(); };
  try {
    webApp.onEvent("homeScreenAdded", added);
    webApp.checkHomeScreenStatus((status) => {
      if (active) onChange(status === "missed" || status === "unknown");
    });
  } catch { /* unsupported client */ }
  return () => {
    active = false;
    try { webApp.offEvent?.("homeScreenAdded", added); } catch { /* unsupported client */ }
  };
}

export function addToHomeScreen(): void {
  try { getTelegramWebApp()?.addToHomeScreen?.(); } catch { /* unsupported client */ }
}

export function selectionHaptic(): void {
  try { getTelegramWebApp()?.HapticFeedback?.selectionChanged?.(); } catch { /* unsupported client */ }
}

export function impactHaptic(style: "light" | "medium" | "heavy" = "light"): void {
  try { getTelegramWebApp()?.HapticFeedback?.impactOccurred?.(style); } catch { /* unsupported client */ }
}

export function successHaptic(): void {
  try { getTelegramWebApp()?.HapticFeedback?.notificationOccurred?.("success"); } catch { /* unsupported client */ }
}

let primaryHapticsBound = false;

/** Light tap feedback on primary/signal CTAs without wiring every screen. */
export function bindPrimaryButtonHaptics(): void {
  if (primaryHapticsBound || typeof document === "undefined") return;
  primaryHapticsBound = true;
  document.addEventListener(
    "click",
    (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const control = target.closest(".era-btn-primary, .era-btn-signal");
      if (!control || (control instanceof HTMLButtonElement && control.disabled)) return;
      impactHaptic("light");
    },
    true,
  );
}
