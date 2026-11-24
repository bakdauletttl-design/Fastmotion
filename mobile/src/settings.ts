// Выбор человека: тема и язык. Хранится на телефоне (в браузере для демо).
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";
import { Lang, setLang } from "./i18n";
import { applyTheme, ThemeId, THEMES } from "./ui";

export type Settings = {
  theme: ThemeId; lang: Lang | "auto";
  themePicked?: boolean; // тему выбрал сам человек (иначе старая изумрудная по умолчанию меняется на «Минимализм»)
  // профиль и настройки, пока хранятся на этом устройстве
  avatar?: string | null; nickname?: string | null; bio?: string | null;
  banner?: string | null; // "accent" | "p1".."p3" (готовые картинки) | своё фото (uri)
  notify?: { clips: boolean; live: boolean; telegram: boolean; news: boolean; sound: boolean };
  privacy?: { topClippers: boolean; publicProfile: boolean; showChannels: boolean };
  data?: { quality: "auto" | "720" | "1080"; wifiOnly: boolean; autoplay: boolean };
};
const KEY = "hypecut_settings";
let current: Settings = { theme: "calm", lang: "auto" };

async function read(): Promise<string | null> {
  try {
    if (Platform.OS === "web") return globalThis.localStorage?.getItem(KEY) ?? null;
    return await SecureStore.getItemAsync(KEY);
  } catch {
    return null;
  }
}

async function write(v: string): Promise<void> {
  try {
    if (Platform.OS === "web") globalThis.localStorage?.setItem(KEY, v);
    else await SecureStore.setItemAsync(KEY, v);
  } catch {}
}

function apply(s: Settings) {
  current = s;
  applyTheme(THEMES[s.theme] ? s.theme : "calm");
  setLang(s.lang);
}

export async function loadSettings(): Promise<Settings> {
  try {
    const raw = await read();
    if (raw) {
      const saved = JSON.parse(raw);
      if (saved.theme === "emerald" && !saved.themePicked) saved.theme = "calm";
      apply({ ...current, ...saved });
    }
  } catch {}
  return current;
}

export const getSettings = () => current;

export async function saveSettings(patch: Partial<Settings>): Promise<Settings> {
  apply({ ...current, ...patch });
  await write(JSON.stringify(current));
  return current;
}
